import base64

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
