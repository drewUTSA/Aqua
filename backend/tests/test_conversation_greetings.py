"""Development contract: local greetings retain the durable security boundary."""

import pytest

from analysis.conversation import greeting_response


@pytest.mark.parametrize(
    "question", ["hello", " HI! ", "Hey, Aqua.", "Good morning", "good evening AQUA!"]
)
def test_whole_greetings_have_only_prose(question):
    reply = greeting_response(question)
    assert reply["status"] == "success"
    assert reply["sql"] == reply["model"] == ""
    assert reply["tables"] == reply["visualizations"] == reply["kpis"] == []
    assert "connected data" in reply["message"]


@pytest.mark.parametrize(
    "question",
    [
        "",
        "hello world",
        "hello; count our loans",
        "Hi, show revenue",
        "HELLO\nSELECT 1",
        "hi USD 200",
        "greeting: hello",
        "what is hello",
        "hello" * 20,
        "你好",
        "thanks",
    ],
)
def test_tasks_and_unknown_messages_are_not_reclassified(question):
    assert greeting_response(question) is None


def test_durable_greeting_ownership_replay_and_followup(world):
    owner, _ = world.client("A")
    peer, _ = world.client("B")
    body = world.body("hello")
    sent = owner.post("/api/v1/chats", json=body)
    assert sent.status_code == 202 and world.analysis.tick()
    snapshot = owner.get(
        "/api/v1/analysis-requests/" + sent.json()["request"]["id"]
    ).json()
    assert snapshot["response"] == greeting_response("hello")
    assert not world.calls
    assert owner.post("/api/v1/chats", json=body).json() == snapshot
    path = f"/api/v1/chats/{snapshot['chat']['id']}/messages"
    assert peer.get(path).status_code == 404
    assert owner.get(path).json()["items"][-1]["response"] == snapshot["response"]
    followup = owner.post(path, json=world.body("Hi, count our records"))
    assert followup.status_code == 202 and world.analysis.tick()
    response = owner.get(path).json()["items"][-1]["response"]
    assert len(world.calls) == 1 and response["tables"][0]["rows"] == [{"value": 7}]
    assert response["sql"] == ""


def test_greeting_cannot_bypass_grant_or_csrf(world):
    denied, _ = world.client("A", grant=False)
    assert denied.post("/api/v1/chats", json=world.body("hello")).status_code == 403
    owner, _ = world.client("B")
    del owner.headers["X-CSRF-Token"]
    assert owner.post("/api/v1/chats", json=world.body("hello")).status_code == 403
    assert not world.calls


def test_greeting_cannot_publish_after_grant_revocation(world):
    owner, user_id = world.client()
    sent = owner.post("/api/v1/chats", json=world.body("hello"))
    assert sent.status_code == 202
    with world.storage.transaction() as conn:
        conn.execute(
            "UPDATE app.dataset_grants SET revoked_at=now() WHERE user_id=%s",
            (user_id,),
        )
    world.analysis.tick()
    snapshot = owner.get(
        "/api/v1/analysis-requests/" + sent.json()["request"]["id"]
    ).json()
    assert snapshot.get("response") is None and not world.calls
