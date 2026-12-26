import time

import pytest
from fastapi.testclient import TestClient

from testsite.app import create_app


@pytest.fixture
def client():
    with TestClient(create_app(), follow_redirects=False) as c:
        yield c


def sign_in(client, kind="cookie", password="correct horse"):
    return client.post(f"/{kind}/login", data={"username": "demo", "password": password})


def test_signed_out_orders_redirect_to_login(client):
    r = client.get("/cookie/orders")
    assert (r.status_code, r.headers["location"]) == (302, "/cookie/login")


def test_cookie_sign_in_shows_orders(client):
    sign_in(client)
    assert '<span id="delivery-date">14 January</span>' in client.get("/cookie/orders").text


def test_wrong_password_is_refused_and_counted(client):
    assert sign_in(client, password="nope").status_code == 401
    assert client.get("/control/state").json() == {"sessions": 0, "login_attempts": 1}


def test_expire_signs_everyone_out(client):
    sign_in(client)
    client.post("/control/expire")
    assert client.get("/cookie/orders").status_code == 302


def test_renewing_cookie_replaces_the_old_one(client):
    sign_in(client, "renewing")
    old = client.cookies["sid"]
    client.get("/renewing/orders")
    assert client.cookies["sid"] != old
    client.cookies.clear()
    client.cookies.set("sid", old)
    assert client.get("/renewing/orders").status_code == 302


def test_token_is_needed_for_order_data(client):
    assert client.get("/api/orders").status_code == 401
    r = client.post("/api/local/login", json={"username": "demo", "password": "correct horse"})
    headers = {"Authorization": f"Bearer {r.json()['token']}"}
    assert client.get("/api/orders", headers=headers).json()["delivery_date"] == "14 January"


def test_challenge_looks_like_cloudflare(client):
    r = client.get("/challenge/orders")
    assert (r.status_code, r.headers["cf-mitigated"]) == (403, "challenge")
    assert "<title>Just a moment...</title>" in r.text


def test_clearance_is_tied_to_the_user_agent(client):
    client.post("/challenge/solve", headers={"user-agent": "A"})
    assert client.get("/challenge/orders", headers={"user-agent": "A"}).status_code == 200
    assert client.get("/challenge/orders", headers={"user-agent": "B"}).status_code == 403


def test_control_changes_the_order(client):
    client.post("/control/orders", json={"delivery_date": "2 February", "status": "On hold"})
    sign_in(client)
    text = client.get("/cookie/orders").text
    assert "2 February" in text
    assert "On hold" in text


def test_guarded_needs_both_clearance_and_sign_in(client):
    sign_in(client)
    assert client.get("/guarded/orders").headers["cf-mitigated"] == "challenge"
    client.post("/challenge/solve")
    assert "Your orders" in client.get("/guarded/orders").text


def test_renewing_a_token_ends_the_old_one(client):
    r = client.post("/api/session-renewing/login", json={"username": "demo", "password": "correct horse"})
    old = {"Authorization": f"Bearer {r.json()['token']}"}
    new = {"Authorization": f"Bearer {client.post('/api/renew', headers=old).json()['token']}"}
    assert client.get("/api/orders", headers=old).status_code == 401
    assert client.get("/api/orders", headers=new).status_code == 200
    assert client.post("/api/renew", headers=old).status_code == 401


def test_order_data_can_be_slow(client):
    client.post("/control/slow", json={"seconds": 0.2})
    start = time.monotonic()
    client.get("/api/orders")
    assert time.monotonic() - start >= 0.2


def test_scripted_pages(client):
    assert client.get("/page/a").status_code == 404
    client.post("/control/page", json={"name": "a", "html": "<h1>Hi</h1>"})
    r = client.get("/page/a")
    assert (r.status_code, r.text, r.headers["content-type"]) == (200, "<h1>Hi</h1>", "text/html; charset=utf-8")
    client.post("/control/page", json={"name": "a", "html": "x", "status": 503, "headers": {"cf-mitigated": "challenge"}})
    r = client.get("/page/a")
    assert (r.status_code, r.headers["cf-mitigated"]) == (503, "challenge")
    assert client.get("/control/visits/a").json() == 2


def test_page_that_lets_you_in_after_running_a_script(client):
    client.post("/control/page", json={"name": "wall", "html": "<h1>In</h1>", "wall": True})
    r = client.get("/page/wall")
    assert r.status_code == 403
    assert "location.reload()" in r.text
    client.cookies.set("passed", "1")
    assert client.get("/page/wall").text == "<h1>In</h1>"
