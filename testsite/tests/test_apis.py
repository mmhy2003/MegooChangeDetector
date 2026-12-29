import pytest
from fastapi.testclient import TestClient
from testsite.app import create_app


@pytest.fixture
def client():
    with TestClient(create_app()) as c:
        yield c


def test_one_answer_after_another(client):
    steps = [{"json": {"a": 1}}, {"text": "[1, 2", "status": 500, "headers": {"X-Is": "broken"}}]
    assert client.post("/control/api", json={"name": "x", "steps": steps}).status_code == 204
    assert client.get("/api-of/x").json() == {"a": 1}
    for _ in range(2):
        r = client.get("/api-of/x")
        assert (r.status_code, r.text, r.headers["x-is"]) == (500, "[1, 2", "broken")
    assert client.get("/api-of/y").status_code == 404


def test_what_was_asked(client):
    client.post("/api-of/x?a=1&a=2", content="text", headers={"X-Key": "k"})
    (asked,) = client.get("/control/api/x").json()
    assert (asked["method"], asked["body"], asked["query"]) == ("POST", "text", [["a", "1"], ["a", "2"]])
    assert asked["headers"]["x-key"] == "k"
