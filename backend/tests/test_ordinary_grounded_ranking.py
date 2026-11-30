"""Free-text, fully bound ranking runs directly while unsupported clauses delegate."""

import sqlite3
from unittest.mock import Mock

import pytest

from nl2sql import pipeline
from nl2sql.config import Settings
from nl2sql.control import Budget, CURRENT
from nl2sql.execute import QueryResult
from nl2sql.generate import Generation
from nl2sql.schema import Column, Schema, Table

SCHEMA = Schema(
    {
        "inspection": Table(
            "inspection",
            (Column("dock", "text", True), Column("mass", "integer", True)),
            (),
            frozenset(),
        )
    }
)
DATA = [("East", 4), ("East", 3), ("West", 7), ("South", 2), ("North", 2)]


def execute(query, settings, max_rows):
    sql = query.sql(dialect="postgres")
    with sqlite3.connect(":memory:") as db:
        db.execute("ATTACH ':memory:' AS public")
        db.execute("CREATE TABLE public.inspection(dock TEXT,mass INTEGER)")
        db.executemany("INSERT INTO public.inspection VALUES (?,?)", DATA)
        cursor = db.execute(sql)
        return QueryResult(
            sql, [field[0] for field in cursor.description], cursor.fetchall(), False
        )


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        (
            "From inspections, which docks share the highest total mass?",
            [("East", 7), ("West", 7)],
        ),
        (
            "From inspections, show the bottom one docks by total mass, including ties.",
            [("North", 2), ("South", 2)],
        ),
        (
            "From inspections, show the top two docks by total mass, including ties. Return dock only. Order by dock descending.",
            [("West",), ("East",)],
        ),
        (
            "From inspections, which docks have the top two distinct total mass values?",
            [("East", 7), ("West", 7), ("North", 2), ("South", 2)],
        ),
    ],
)
def test_unmarked_chat_preserves_all_peers_without_generation(
    monkeypatch, question, expected
):
    provider = Mock(side_effect=AssertionError("bounded rank needed no model"))
    monkeypatch.setattr(pipeline, "generate_sql", provider)
    monkeypatch.setattr(pipeline, "execute", execute)
    answer = pipeline.answer_question(question, Settings(), SCHEMA)
    assert answer.rows == expected and answer.error is None
    assert answer.attempts == 0 and answer.model == "Aqua grouped ranking"
    provider.assert_not_called()


@pytest.mark.parametrize(
    "question",
    [
        "From inspections, which docks share the highest total mass after Tuesday?",
        "From inspections, which docks share the highest total mass where mass exceeds two?",
        "From inspections, which docks share the highest average mass?",
        "From inspections, which docks share the highest total mass and count?",
        "From inspections joined to parcels, which docks share the highest total mass?",
        "From inspections, show exactly two docks by total mass, including ties.",
    ],
)
def test_unsupported_constraints_are_not_dropped(monkeypatch, question):
    provider = Mock(
        return_value=Generation("SELECT dock FROM inspection", "", "fixture")
    )
    monkeypatch.setattr(pipeline, "generate_sql", provider)
    monkeypatch.setattr(pipeline, "execute", execute)
    answer = pipeline.answer_question(question, Settings(), SCHEMA)
    assert provider.call_count == 1 and answer.model == "fixture"


def test_ambiguous_group_binding_preserves_the_selected_planner(monkeypatch):
    other = Table("warehouse", SCHEMA.tables["inspection"].columns, (), frozenset())
    schema = Schema({**SCHEMA.tables, "warehouse": other})
    provider = Mock(
        return_value=Generation("SELECT dock FROM inspection", "", "fixture")
    )
    monkeypatch.setattr(pipeline, "generate_sql", provider)
    monkeypatch.setattr(pipeline, "execute", execute)
    answer = pipeline.answer_question(
        "Which docks share the highest total mass?", Settings(), schema
    )
    assert provider.call_count == 1 and answer.model == "fixture"


def test_existing_answer_size_off_setting_disables_automatic_peer_compiler(monkeypatch):
    provider = Mock(
        return_value=Generation("SELECT dock FROM inspection", "", "fixture")
    )
    monkeypatch.setattr(pipeline, "generate_sql", provider)
    monkeypatch.setattr(pipeline, "execute", execute)
    answer = pipeline.answer_question(
        "From inspections, which docks share the highest total mass?",
        Settings(answer_size_rules=False),
        SCHEMA,
    )
    assert provider.call_count == 1 and answer.model == "fixture"


def test_followup_uses_the_contextual_planner(monkeypatch):
    provider = Mock(
        return_value=Generation("SELECT dock FROM inspection", "", "fixture")
    )
    monkeypatch.setattr(pipeline, "generate_sql", provider)
    monkeypatch.setattr(pipeline, "execute", execute)
    token = CURRENT.set(
        Budget(
            1e20,
            lambda _: None,
            ({"question": "Prior population", "sql": "SELECT dock FROM inspection"},),
            "digest",
        )
    )
    try:
        answer = pipeline.answer_question(
            "From inspections, which docks share the highest total mass?",
            Settings(),
            SCHEMA,
        )
    finally:
        CURRENT.reset(token)
    assert provider.call_count == 1 and answer.model == "fixture"
