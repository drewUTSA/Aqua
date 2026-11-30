"""A pie follow-up reuses the owner's saved result through the durable chat API."""

import pytest

from tests.workspace_fixtures import GOOD

CATEGORY_RESULT = {
    **GOOD,
    "sql": "SELECT category, sum(amount) AS total_amount FROM orders GROUP BY 1",
    "message": "Category totals",
    "tables": [
        {
            "id": "result",
            "title": "Category totals",
            "columns": [
                {"key": "category", "label": "Category", "type": "string"},
                {
                    "key": "total_amount",
                    "label": "Total amount",
                    "type": "currency",
                    "currency": "CZK",
                    "fractionDigits": 2,
                },
                {"key": "percentage", "label": "Percentage", "type": "number"},
            ],
            "rows": [{"category": "C", "total_amount": 12000.0, "percentage": 100}],
        }
    ],
}
FOLLOWUP = "yes now make me a pi chart of this data."


@pytest.fixture
def categories(world, monkeypatch):
    original = world.answer

    def answer(question, model, session, settings):
        original(question, model, session, settings)
        return {**CATEGORY_RESULT, "tables": [dict(CATEGORY_RESULT["tables"][0])]}

    monkeypatch.setattr("main.app.state.workspace_query", answer)
    return world


def _follow(world, client, chat_id, question=FOLLOWUP):
    path = f"/api/v1/chats/{chat_id}/messages"
    sent = client.post(path, json=world.body(question))
    assert sent.status_code == 202, sent.text
    assert world.analysis.tick()
    saved = client.get("/api/v1/analysis-requests/" + sent.json()["request"]["id"])
    assert saved.status_code == 200, saved.text
    return saved.json()["response"], path


def test_pie_followup_reuses_saved_result_without_model_or_query(categories):
    world = categories
    alice, _ = world.client("A")
    first = world.submit(alice, "Total amount by category")
    assert len(world.calls) == 1
    response, path = _follow(world, alice, first["chat"]["id"])
    assert (
        len(world.calls) == 1
    ), "a chart-only follow-up must not call the model or database"
    assert response["sql"] == "" and "SELECT" not in str(response)
    chart = response["presentation"]["charts"][0]
    assert chart["type"] == "pie" and chart["series"][0] == {
        "key": "total_amount",
        "label": "Total amount",
        "unit": "CZK",
    }
    assert response["tables"][0]["rows"] == CATEGORY_RESULT["tables"][0]["rows"]
    assert "100%" in response["message"] and response["model"] == ""
    history = alice.get(path).json()["items"]
    assert history[-1]["response"]["presentation"] == response["presentation"]
    assert all(
        item.get("response", {}) is None or item["response"].get("sql", "") == ""
        for item in history
    )


def test_other_people_cannot_read_or_chart_the_saved_result(categories):
    world = categories
    alice, _ = world.client("A")
    bob, _ = world.client("B")
    first = world.submit(alice, "Total amount by category")
    path = f"/api/v1/chats/{first['chat']['id']}/messages"
    assert bob.get(path).status_code == 404
    assert bob.post(path, json=world.body(FOLLOWUP)).status_code == 404


def test_new_population_goes_to_normal_analysis(categories):
    world = categories
    alice, _ = world.client("A")
    first = world.submit(alice, "Total amount by category")
    _follow(
        world,
        alice,
        first["chat"]["id"],
        "make a pie chart of this data but only for March",
    )
    assert len(world.calls) == 2


def test_followup_without_a_saved_table_explains_instead_of_querying(world):
    alice, _ = world.client("A")
    first = world.submit(alice, "hello")
    assert first["response"]["tables"] == []
    response, _ = _follow(world, alice, first["chat"]["id"], "pie chart please")
    assert not world.calls
    assert (
        response["presentation"]["charts"] == []
        and "Ask the data question first" in response["message"]
    )
