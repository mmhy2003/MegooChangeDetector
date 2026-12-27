import base64
import json

import pytest
from fastapi.testclient import TestClient
from testsite.app import create_app
from testsite.telegram import TOKEN


@pytest.fixture
def client():
    with TestClient(create_app()) as c:
        yield c


def test_the_push_service_keeps_messages_for_each_device(client):
    assert client.post("/push/a", content=b"\x00\xff", headers={"TTL": "60"}).status_code == 201
    (message,) = client.get("/control/push/a").json()
    assert (base64.b64decode(message["body"]), message["headers"]["ttl"]) == (b"\x00\xff", "60")
    assert client.get("/control/push/b").json() == []


def test_the_push_service_answers_what_it_is_told(client):
    client.post("/control/push", json={"id": "a", "status": 429, "retry_after": 7})
    r = client.post("/push/a", content=b"x")
    assert (r.status_code, r.headers["retry-after"]) == (429, "7")
    assert client.post("/push/b", content=b"x").status_code == 201


def telegram(client, method, token=TOKEN, **fields):
    return client.post(f"/telegram/bot{token}/{method}", json=fields)


def test_telegram_knows_one_token(client):
    assert telegram(client, "getMe").json()["result"]["username"] == "megoo_test_bot"
    r = telegram(client, "getMe", token="1:x")  # noqa: S106
    assert (r.status_code, r.json()["ok"]) == (401, False)


def test_telegram_passes_updates_on_until_they_are_confirmed(client):
    client.post(
        "/control/telegram", json={"updates": [{"message": {"text": "a"}}, {"message": {"text": "b"}}]}
    )
    assert [u["update_id"] for u in telegram(client, "getUpdates").json()["result"]] == [1, 2]
    assert [u["message"]["text"] for u in telegram(client, "getUpdates", offset=2).json()["result"]] == ["b"]
    assert telegram(client, "getUpdates", offset=3).json()["result"] == []


def test_telegram_keeps_calls_and_fails_once_when_told(client):
    error = {"error_code": 403, "description": "Forbidden"}
    client.post("/control/telegram", json={"method": "sendMessage", "error": error})
    assert telegram(client, "sendMessage", text="x").status_code == 403
    assert telegram(client, "sendMessage", text="y").status_code == 200
    calls = client.get("/control/telegram").json()
    assert calls == [{"method": "sendMessage", "text": "x"}, {"method": "sendMessage", "text": "y"}]


def test_ai_models_do_one_step_after_another(client):
    steps = [{"status": 429}, {"answer": {"a": 1}, "delay": 0}]
    client.post("/control/ai", json={"key": "k", "steps": steps})

    def ask(key="k"):
        headers = {"Authorization": f"Bearer {key}"}
        return client.post("/ai/v1/chat/completions", json={"model": "m", "messages": []}, headers=headers)

    assert ask().status_code == 429
    for _ in range(2):  # the last step stays
        assert ask().json()["choices"][0]["message"]["content"] == '{"a": 1}'
    assert len(client.get("/control/ai/k").json()) == 3
    assert client.get("/control/ai/other").json() == []


def test_ollama_only_has_the_models_it_was_given(client):
    client.post("/control/ai", json={"key": "small", "steps": [{"text": "hm"}]})
    asked = [client.post("/ollama/api/chat", json={"model": name}) for name in ("small", "large")]
    assert asked[0].json()["message"]["content"] == "hm"
    assert asked[1].status_code == 404


def test_ai_points_at_a_part_of_a_page(client):
    picks = [{"contains": "$129", "name": "Price"}, {"contains": "nowhere", "name": "x"}]
    client.post("/control/ai", json={"key": "p", "steps": [{"picks": picks}]})
    messages = [{"role": "user", "content": "It costs $129\n[1] main\n  [2] p: $129"}]
    body = {"model": "m", "messages": messages}
    answer = client.post("/ai/v1/chat/completions", json=body, headers={"Authorization": "Bearer p"}).json()
    found = json.loads(answer["choices"][0]["message"]["content"])
    assert found == {"areas": [{"part": 2, "name": "Price", "may_disappear": False}]}
