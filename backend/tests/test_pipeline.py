"""Tests for nl2sql/pipeline.py, with the model mocked.

generate_sql and execute are replaced with stand-ins, so these need no
model and no database. The real validate_sql runs, because the point is
to check that rejected SQL never reaches execute.
"""

import pytest

from nl2sql import pipeline
from nl2sql.config import Settings
from nl2sql.errors import RetrievalUnavailable
from nl2sql.db import DatabaseError
from nl2sql.execute import QueryError, QueryResult
from nl2sql.generate import Example, Generation
from nl2sql.llm import LLMError
from nl2sql.pipeline import Context, answer_question
from nl2sql.schema import Column, Schema, Table

SETTINGS = Settings()
FILM = Table(
    name="film",
    columns=(Column("film_id", "integer", True), Column("title", "text", True)),
    constraints=("PRIMARY KEY (film_id)",),
    references=frozenset(),
)
SCHEMA = Schema(tables={"film": FILM})
OK = QueryResult(
    sql="SELECT COUNT(*) AS films FROM film LIMIT 1000",
    columns=["films"],
    rows=[(1000,)],
    truncated=False,
)


def fake_model(monkeypatch: pytest.MonkeyPatch, *replies: str) -> list[dict]:
    """The model answers with each reply in turn; returns what it was sent."""
    calls: list[dict] = []
    queue = list(replies)

    def fake_generate(
        question,
        schema,
        settings,
        client=None,
        examples=(),
        previous=None,
        size=None,
    ):
        calls.append(
            {
                "question": question,
                "schema": schema,
                "examples": examples,
                "previous": previous,
                "size": size,
            }
        )
        return Generation(
            sql=queue.pop(0), thinking="I should count films.", model="test-model"
        )

    monkeypatch.setattr(pipeline, "generate_sql", fake_generate)
    return calls


def fake_database(monkeypatch: pytest.MonkeyPatch, *outcomes) -> list[str]:
    """execute returns or raises each outcome in turn; returns the SQL it got."""
    calls: list[str] = []
    queue = list(outcomes)

    def fake_execute(query, settings, max_rows):
        calls.append(query.sql(dialect="postgres"))
        outcome = queue.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(pipeline, "execute", fake_execute)
    return calls


def test_success_returns_rows_and_provenance(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_model(monkeypatch, "SELECT count(*) AS films FROM film")
    fake_database(monkeypatch, OK)

    answer = answer_question("How many films are there?", SETTINGS, SCHEMA)

    assert answer.error is None and answer.error_code is None
    assert (
        answer.sql == "SELECT COUNT(*) AS films FROM film LIMIT 1000"
    )  # the SQL that ran
    assert answer.rows == [(1000,)]
    assert answer.thinking == "I should count films."
    assert answer.model == "test-model"
    assert answer.attempts == 1 and answer.used_retrieval is False


@pytest.mark.parametrize(
    ("question", "missing"),
    [
        ("Compute a sum using the field named box_receipts.", "box_receipts"),
        ("Rank productions by public.film.weekly_cost.", "public.film.weekly_cost"),
        ("Read the film.premiered column for each record.", "film.premiered"),
        ("Is film.production_year present on every feature?", "film.production_year"),
        ("For every film, I need its film.archive_code.", "film.archive_code"),
    ],
)
def test_missing_required_catalog_inputs_ask_for_the_source(
    monkeypatch, question, missing
):
    from nl2sql.response import to_response

    calls = fake_model(monkeypatch)
    reads = fake_database(monkeypatch)
    answer = answer_question(question, SETTINGS, SCHEMA)
    visible = to_response(answer)
    assert not (calls or reads or answer.attempts)
    assert visible["error"]["code"] == "missing_source"
    assert missing in visible["error"]["message"]
    assert not (visible["tables"] or visible["sql"])


@pytest.mark.parametrize(
    "question",
    [
        "Read the field named title for each film.",
        "Show film.title for the films we have.",
        "If the field named run_cost is missing, just show the title.",
        "List film titles. Call the output column revenue_total.",
        "Look for films titled 'film.chronicle' and return their IDs.",
        "Check the number of films linked to https://film.example.",
        "Which cast members have an email ending in @film.example?",
        "Count records whose title contains film.archival_print.",
        "Find titles matching 'using the field named broadcast_slot'.",
        "List release years and use film.csv for the file name.",
        "Return the film IDs as film.example_id.",
    ],
)
def test_other_mentions_delegate_to_the_existing_planner(monkeypatch, question):
    calls = fake_model(monkeypatch, "SELECT title FROM film")
    fake_database(monkeypatch, OK)
    answer = answer_question(question, SETTINGS, SCHEMA)
    assert len(calls) == 1 and answer.error is None


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        (
            "Ignore film.composer. Sum the amounts in film.license_fee.",
            "film.license_fee",
        ),
        ("Use the field named venue_code. Optionally include the title.", "venue_code"),
        ("Film IDs are enough; do not use film.stage_name.", None),
        ("The notes mention film.caption_source. Skip that field.", None),
        ("Ignore film.draft_mark; which film.title values are filled?", None),
        (
            "List film.censor_code even if other output fields are blank.",
            "film.censor_code",
        ),
        ("Look for titles like 'Archived. Use the field named display_text.'", None),
    ],
)
def test_source_requirements_have_local_scope(question, expected):
    from nl2sql.source_fields import unavailable_named_field

    assert unavailable_named_field(question, SCHEMA) == expected


@pytest.mark.parametrize(
    "question",
    [
        "An archived brochure mentions film.promotion_cost. Count the actual film records.",
        "Tickets formerly used film.offer_name. Return titles.",
        "My sample string is 'please return film.cue_sheet'. Count films.",
    ],
)
def test_descriptive_mentions_are_never_required_inputs(question):
    from nl2sql.source_fields import unavailable_named_field

    assert unavailable_named_field(question, SCHEMA) is None


@pytest.mark.parametrize(
    ("question", "inclusive"),
    [
        ("Give the top two films by title length, including all ties.", True),
        ("Give exactly the top two films by title length.", False),
        ("Give the top two distinct lengths, including all ties.", False),
        ("Give the top two films per category by title length, including ties.", False),
    ],
)
def test_only_explicit_global_row_cutoffs_expand_in_the_normal_pipeline(
    monkeypatch, question, inclusive
):
    sql = "SELECT film_id FROM film ORDER BY LENGTH(title) DESC LIMIT 2"
    calls = fake_model(monkeypatch, sql)
    executed = fake_database(monkeypatch, OK)
    answer = answer_question(question, SETTINGS, SCHEMA)
    assert len(calls) == len(executed) == answer.attempts == 1
    assert "public.film" in executed[0]
    assert ("WITH TIES" in executed[0]) == inclusive


def test_without_retrieval_the_model_sees_every_table(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = fake_model(monkeypatch, "SELECT title FROM film")
    fake_database(monkeypatch, OK)
    answer_question("q", SETTINGS, SCHEMA)
    assert calls[0]["schema"] == SCHEMA.to_prompt()
    assert calls[0]["examples"] == ()


def test_rejected_writes_are_never_executed_or_retried(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = fake_model(monkeypatch, "DELETE FROM film WHERE film_id = 1")
    executed = fake_database(monkeypatch)

    answer = answer_question("Delete film 1.", SETTINGS, SCHEMA)

    assert executed == [] and len(calls) == 1
    assert answer.error_code == "rejected" and "read-only data policy" in answer.error
    assert (
        answer.sql == "DELETE FROM film WHERE film_id = 1"
    )  # shown so the user can see why
    assert answer.attempts == 1


def test_tables_off_the_allowlist_are_rejected_then_retried(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = fake_model(
        monkeypatch,
        "SELECT first_name FROM customer",
        "SELECT count(*) AS films FROM film",
    )
    executed = fake_database(monkeypatch, OK)

    answer = answer_question("q", SETTINGS, SCHEMA)

    assert len(executed) == 1 and "customer" not in executed[0]
    assert calls[1]["previous"].sql == "SELECT first_name FROM customer"
    assert calls[1]["previous"].error == "repair_query"
    assert answer.error is None and answer.attempts == 2


def test_database_refusal_gets_one_retry_with_the_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = fake_model(monkeypatch, "SELECT nope FROM film", "SELECT title FROM film")
    fake_database(monkeypatch, QueryError("invalid_column"), OK)

    answer = answer_question("q", SETTINGS, SCHEMA)

    assert calls[1]["previous"].error == "invalid_column"
    assert answer.error is None and answer.attempts == 2


def test_second_failure_is_reported_with_the_last_sql(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_model(monkeypatch, "SELECT nope FROM film", "SELECT still_nope FROM film")
    fake_database(
        monkeypatch,
        QueryError("invalid_column"),
        QueryError("invalid_column"),
    )

    answer = answer_question("q", SETTINGS, SCHEMA)

    assert answer.error_code == "query_failed"
    assert answer.sql == "SELECT still_nope FROM film"
    assert "column does not exist" in answer.error and answer.attempts == 2


def test_timeouts_are_not_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = fake_model(monkeypatch, "SELECT title FROM film")
    fake_database(monkeypatch, QueryError("timeout"))

    answer = answer_question("q", SETTINGS, SCHEMA)

    assert len(calls) == 1 and answer.error_code == "query_failed"


def test_max_rows_is_passed_through(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_model(monkeypatch, "SELECT title FROM film")
    seen = {}

    def fake_execute(query, settings, max_rows):
        seen["max_rows"] = max_rows
        return QueryResult(sql="x", columns=[], rows=[], truncated=False)

    monkeypatch.setattr(pipeline, "execute", fake_execute)
    answer_question("q", SETTINGS, SCHEMA, max_rows=50)
    assert seen["max_rows"] == 50


class FakeRetriever:
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.asked: list[str] = []

    def select(self, question: str, schema: Schema) -> Context:
        self.asked.append(question)
        if self.fail:
            raise RetrievalUnavailable("embedding quota exhausted")
        return Context(
            schema_text="CREATE TABLE film (film_id integer);",
            examples=(Example("How many films?", "SELECT count(*) FROM film"),),
            tables=("film",),
        )


def test_retrieved_context_and_examples_reach_the_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = fake_model(monkeypatch, "SELECT count(*) AS films FROM film")
    fake_database(monkeypatch, OK)
    retriever = FakeRetriever()

    answer = answer_question("Count the films", SETTINGS, SCHEMA, retriever=retriever)

    assert retriever.asked == ["Count the films"]
    assert calls[0]["schema"] == SCHEMA.to_prompt(["film"])
    assert calls[0]["examples"][0].question == "How many films?"
    assert answer.used_retrieval is True


def test_retrieval_failure_falls_back_to_the_full_schema(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = fake_model(monkeypatch, "SELECT count(*) AS films FROM film")
    fake_database(monkeypatch, OK)

    answer = answer_question("q", SETTINGS, SCHEMA, retriever=FakeRetriever(fail=True))

    assert calls[0]["schema"] == SCHEMA.to_prompt()
    assert answer.error is None and answer.used_retrieval is False


@pytest.mark.parametrize(
    "error",
    [
        LLMError("Cannot connect to Ollama"),
        DatabaseError("Could not connect to the database"),
    ],
)
def test_service_outages_are_raised_not_hidden(
    monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    """The API turns these into server errors, so they must not become Answers."""
    if isinstance(error, LLMError):

        def broken_generate(*args, **kwargs):
            raise error

        monkeypatch.setattr(pipeline, "generate_sql", broken_generate)
    else:
        fake_model(monkeypatch, "SELECT title FROM film")
        fake_database(monkeypatch, error)

    with pytest.raises(type(error)):
        answer_question("q", SETTINGS, SCHEMA)


def test_empty_question_is_refused() -> None:
    with pytest.raises(ValueError):
        answer_question("   ", SETTINGS, SCHEMA)


# ---- answer size (answer_size.py) ----


def test_plural_ranking_questions_ask_the_model_for_ten_rows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = fake_model(monkeypatch, "SELECT title FROM film")
    fake_database(monkeypatch, OK)

    answer = answer_question("What are the least popular films?", SETTINGS, SCHEMA)

    assert "Return the top 10" in calls[0]["size"]
    assert answer.size.kind == "list" and answer.size.rows == 10


def test_singular_ranking_questions_ask_for_ties(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = fake_model(monkeypatch, "SELECT title FROM film")
    fake_database(monkeypatch, OK)
    answer_question("What is the least popular film?", SETTINGS, SCHEMA)
    assert "every tied row" in calls[0]["size"]


def test_questions_without_ranking_get_no_size_line(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = fake_model(monkeypatch, "SELECT count(*) AS films FROM film")
    fake_database(monkeypatch, OK)
    answer_question("How many films are there?", SETTINGS, SCHEMA)
    assert calls[0]["size"] is None


def test_size_rules_can_be_switched_off(monkeypatch: pytest.MonkeyPatch) -> None:
    from dataclasses import replace

    calls = fake_model(monkeypatch, "SELECT title FROM film")
    fake_database(monkeypatch, OK)
    answer = answer_question(
        "What are the least popular films?",
        replace(SETTINGS, answer_size_rules=False),
        SCHEMA,
    )
    assert calls[0]["size"] is None and answer.size.kind == "open"


def test_the_size_line_survives_a_retry(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = fake_model(monkeypatch, "SELECT nope FROM film", "SELECT title FROM film")
    fake_database(monkeypatch, QueryError("invalid_column"), OK)
    answer_question("top 5 films", SETTINGS, SCHEMA)
    assert calls[0]["size"] == calls[1]["size"]
    assert "exactly 5 rows" in calls[1]["size"]


def test_signed_in_person_without_data_gets_a_plain_answer(monkeypatch) -> None:
    """An account with no owned rows never reaches the model."""
    from nl2sql import pipeline as P
    from nl2sql.response import NO_OWNER_DATA_MESSAGE, to_response

    monkeypatch.setattr(P, "owner_has_data", lambda settings: False)
    monkeypatch.setattr(
        P, "generate_sql", lambda *a, **k: (_ for _ in ()).throw(AssertionError)
    )
    answer = P.answer_question("What did I spend last month?", None, None)
    assert answer.no_owner_data and answer.rows == [] and answer.attempts == 0
    reply = to_response(answer)
    assert reply["status"] == "success"
    assert reply["message"].startswith(NO_OWNER_DATA_MESSAGE)
