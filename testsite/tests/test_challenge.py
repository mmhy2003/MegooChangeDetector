import pytest
from fastapi.testclient import TestClient
from testsite.app import create_app

A = {"user-agent": "A", "accept-language": "en-US"}


@pytest.fixture
def client():
    with TestClient(create_app(), follow_redirects=False) as c:
        c.post("/control/page", json={"name": "x", "html": "<p>14 January</p>"})
        yield c


def mode(client, mode, name="x"):
    assert client.post("/control/challenge", json={"name": name, "mode": mode}).status_code == 204


def challenged(client, **headers):
    r = client.get("/gate/x/page/x", headers=A | headers)
    return r.headers.get("cf-mitigated") == "challenge" and r.status_code == 403


def solve(client):
    return client.post("/gate/x/solve", headers=A)


def test_without_a_mode_the_gate_is_open(client):
    assert client.get("/gate/x/page/x").text == "<p>14 January</p>"


def test_clearance_belongs_to_what_the_browser_says(client):
    mode(client, "passes")
    assert challenged(client)
    solve(client)
    assert not challenged(client)
    assert not challenged(client, **{"accept-language": "de"})
    assert challenged(client, **{"user-agent": "B"})
    assert challenged(client, **{"sec-ch-ua": '"Chromium";v="1"'})


def test_the_same_browser_only(client):
    mode(client, "same_browser_only")
    solve(client)
    assert not challenged(client)
    assert challenged(client, **{"accept-language": "de"})


def test_never(client):
    mode(client, "never")
    solve(client)
    assert challenged(client)


def test_asking_again(client):
    mode(client, "passes")
    solve(client)
    mode(client, "passes")
    assert challenged(client)
    mode(client, "off")
    assert not challenged(client)


def test_counts(client):
    mode(client, "passes")
    challenged(client)
    solve(client)
    challenged(client)
    assert client.get("/control/challenge/x").json() == {"challenged": 1, "solved": 1, "visits": 2}


def test_signing_in_behind_the_gate(client):
    mode(client, "passes")
    solve(client)
    form = client.get("/gate/x/cookie/login", headers=A).text
    assert 'action="/gate/x/cookie/login"' in form
    r = client.post(
        "/gate/x/cookie/login", headers=A, data={"username": "demo-a", "password": "correct horse"}
    )
    assert (r.status_code, r.headers["location"]) == (302, "/gate/x/cookie/orders")
    assert "Your orders" in client.get("/gate/x/cookie/orders", headers=A).text


def test_sets_a_cookie_of_its_own_with_every_answer(client):
    mode(client, "passes")
    solve(client)
    first = client.get("/gate/x/page/x", headers=A).cookies["__cf_bm"]
    assert client.get("/gate/x/page/x", headers=A).cookies["__cf_bm"] != first


def test_by_hand(client):
    mode(client, "by_hand")
    solve(client)
    assert challenged(client)
    client.post("/gate/x/solve?by_hand", headers=A)
    assert not challenged(client)
