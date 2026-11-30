"""Unrelated astronomy development cases; no protected model-evaluation data."""

import sqlite3
from unittest.mock import Mock

import pytest

from nl2sql import pipeline, query_service
from nl2sql.config import Settings
from nl2sql.control import Budget, CURRENT, ExecutionStopped
from nl2sql.execute import QueryResult
from nl2sql.generate import Generation
from nl2sql.grouped_rank import compile_grouped_rank
from nl2sql.rank_row_filters import filtered_question
from nl2sql.schema import Column, Schema, Table
from workspace.result_view import employee_result

SCHEMA = Schema(
    {
        "observation": Table(
            "observation",
            (
                Column("station", "text", True),
                Column("energy", "integer", True),
                Column("exposure", "numeric", True),
                Column("campaign", "integer", True),
            ),
            (),
            frozenset(),
        )
    }
)
DATA = [
    ("Atlas", 10, 4, 1),
    ("Atlas", 20, 9, 1),
    ("Lyra", 20, 8, 1),
    ("Draco", 8, 10, 2),
    ("Vela", 8, 3, 2),
]
SETTINGS = Settings(llm_provider="ollama", llm_fallback=False)


def executor(data):
    """A stand-in for the database executor that runs the SQL against `data`."""

    def execute(query, settings, max_rows):
        sql = query.sql(dialect="postgres")
        with sqlite3.connect(":memory:") as db:
            db.execute("ATTACH ':memory:' AS public")
            db.execute(
                "CREATE TABLE public.observation(station TEXT, energy INTEGER, exposure NUMERIC, campaign INTEGER)"
            )
            db.executemany("INSERT INTO public.observation VALUES(?,?,?,?)", data)
            cursor = db.execute(sql)
            rows = cursor.fetchall()
            return QueryResult(
                sql,
                [column[0] for column in cursor.description],
                rows[:max_rows],
                len(rows) > max_rows,
            )

    return execute


execute = executor(DATA)


def run(question):
    return query_service.run(
        question,
        "ollama",
        SETTINGS,
        "fictional-observatory-operator",
        1,
        1,
        include_metadata=True,
        first_chat_input=True,
        schema_reader=lambda _: SCHEMA,
        retriever_factory=lambda _: None,
    )


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        (
            "From observations where exposure is at least 5, which stations share the highest total energy?",
            [("Atlas", 20), ("Lyra", 20)],
        ),
        (
            "From observations where exposure between 7.5 and 9, show the top one stations by total energy, including ties.",
            [("Atlas", 20), ("Lyra", 20)],
        ),
        (
            "Using observations where exposure >= 5 and campaign equals 1, show the top one stations by total energy, including ties. Return station only. Order by station descending.",
            [("Lyra",), ("Atlas",)],
        ),
        (
            "In observations where exposure above 4, which stations share the most observations?",
            [("Atlas", 1), ("Draco", 1), ("Lyra", 1)],
        ),
        (
            "From observations where exposure less than 10, show the bottom one stations by total energy, including ties.",
            [("Vela", 8)],
        ),
    ],
)
def test_filtered_ties_use_the_real_service_and_never_a_provider(
    monkeypatch, question, expected
):
    provider = Mock(side_effect=AssertionError("complete rank needs no provider"))
    monkeypatch.setattr(pipeline, "generate_sql", provider)
    monkeypatch.setattr(pipeline, "execute", execute)
    response, status = run(question)
    assert status == 200 and response["status"] == "success"
    table = response["tables"][0]
    keys = [column["key"] for column in table["columns"]]
    assert [tuple(row[key] for key in keys) for row in table["rows"]] == expected
    assert response["model"] == "Aqua grouped ranking"
    assert " WHERE " in response["sql"]
    assert employee_result(response)["sql"] == ""
    provider.assert_not_called()


# Zero is a real total and a real bound: neither may be dropped as "empty".
ZERO_DATA = [*DATA, ("Orion", 0, 6, 1), ("Pyxis", 0, 0, 1)]


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        (
            "From observations where exposure is at least 0, show the bottom one stations by total energy, including ties.",
            [("Orion", 0), ("Pyxis", 0)],
        ),
        (
            "From observations where exposure above 0, show the bottom one stations by total energy, including ties.",
            [("Orion", 0)],
        ),
        (
            "From observations where energy equals 0, which stations share the most observations?",
            [("Orion", 1), ("Pyxis", 1)],
        ),
    ],
)
def test_zero_totals_and_zero_bounds_are_kept(monkeypatch, question, expected):
    provider = Mock(side_effect=AssertionError("complete rank needs no provider"))
    monkeypatch.setattr(pipeline, "generate_sql", provider)
    monkeypatch.setattr(pipeline, "execute", executor(ZERO_DATA))
    answer = pipeline.answer_question(question, SETTINGS, SCHEMA)
    assert answer.error is None and answer.rows == expected
    assert answer.model == "Aqua grouped ranking"
    provider.assert_not_called()


@pytest.mark.parametrize(
    "condition",
    [
        "exposure above 5 or campaign equals 1",
        "exposure above 5 and unknown_field equals 1",
        "exposure between 9 and 3",
        "exposure above 5 and campaign equals 1 and energy above 0 and energy below 99",
        "exposure above 5 unless campaign equals 2",
        "exposure above 5 after Tuesday",
        "station equals 5",
        "exposure above NaN",
        "exposure above 1e10",
        "exposure above 0; DELETE FROM observation",
        "exposure above 1234567890123",
        "exposure above 0.123456789",
    ],
)
def test_incomplete_or_unbound_filters_delegate_the_entire_question(
    monkeypatch, condition
):
    question = f"From observations where {condition}, which stations share the highest total energy?"
    assert compile_grouped_rank(question, SCHEMA, tuple(SCHEMA.tables)) is None
    provider = Mock(
        return_value=Generation("SELECT station FROM observation", "", "stand-in")
    )
    monkeypatch.setattr(pipeline, "generate_sql", provider)
    monkeypatch.setattr(pipeline, "execute", execute)
    answer = pipeline.answer_question(question, SETTINGS, SCHEMA)
    assert provider.call_args.args[0] == question
    assert answer.model == "stand-in" and provider.call_count == 1


def test_unknown_trailing_ranking_clause_is_not_removed():
    question = "From observations where exposure above 4, which stations share the highest total energy after Monday?"
    assert compile_grouped_rank(question, SCHEMA, tuple(SCHEMA.tables)) is None


def test_filter_limits_and_decimal_rendering_are_bounded():
    parsed = filtered_question(
        "From observations where exposure >= +.5 and energy at most -2, which stations share the highest total energy?"
    )
    assert [(item.operator, item.value) for item in parsed[1]] == [
        (">=", "0.5"),
        ("<=", "-2"),
    ]
    assert filtered_question("x" * 641) is None


def test_filtered_compiler_preserves_answer_size_off_and_followup(monkeypatch):
    question = "From observations where exposure above 4, which stations share the highest total energy?"
    provider = Mock(
        return_value=Generation("SELECT station FROM observation", "", "stand-in")
    )
    monkeypatch.setattr(pipeline, "generate_sql", provider)
    monkeypatch.setattr(pipeline, "execute", execute)
    answer = pipeline.answer_question(
        question, Settings(answer_size_rules=False), SCHEMA
    )
    assert answer.model == "stand-in"
    token = CURRENT.set(
        Budget(
            1e20,
            lambda _: None,
            ({"question": "Prior scope", "sql": "SELECT station FROM observation"},),
            "prior",
        )
    )
    try:
        answer = pipeline.answer_question(question, SETTINGS, SCHEMA)
        assert answer.model == "stand-in"
    finally:
        CURRENT.reset(token)
    assert provider.call_count == 2


def test_event_objects_can_be_stored_values_and_must_reach_the_planner(monkeypatch):
    schema = Schema(
        {
            "process_record": Table(
                "process_record",
                (
                    Column("record_id", "integer", True),
                    Column("completed_process", "text", True),
                ),
                (),
                frozenset(),
            )
        }
    )
    question = "Which process records completed a sanitization?"
    sql = "SELECT record_id FROM process_record WHERE completed_process ILIKE 'sanitization'"
    provider = Mock(return_value=Generation(sql, "", "stand-in"))
    database = Mock(return_value=QueryResult(sql, ["record_id"], [(4,)], False))
    monkeypatch.setattr(pipeline, "generate_sql", provider)
    monkeypatch.setattr(pipeline, "execute", database)
    answer = pipeline.answer_question(question, SETTINGS, schema)
    assert answer.error is None and answer.rows == [(4,)]
    assert provider.call_count == database.call_count == 1
    assert provider.call_args.args[0] == question


def test_ranking_compiler_keeps_expired_worker_budget(monkeypatch):
    token = CURRENT.set(Budget(0, lambda _: None, (), "expired"))
    try:
        with pytest.raises(ExecutionStopped):
            pipeline.answer_question(
                "How many observations completed a magnetic calibration?",
                SETTINGS,
                SCHEMA,
            )
    finally:
        CURRENT.reset(token)
