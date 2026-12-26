"""Sign-ins that belong to one user, so that tests side by side don't end each other's."""

import re

import pytest
from fastapi.testclient import TestClient
from testsite.app import create_app

PASSWORD = "correct horse"


@pytest.fixture
def client():
    with TestClient(create_app(), follow_redirects=False) as c:
        yield c


def sign_in(client, kind="cookie", username="demo-a", password=PASSWORD):
    return client.post(f"/{kind}/login", data={"username": username, "password": password, "region": "eu"})


def user(client, name="demo-a"):
    return client.get(f"/control/user/{name}").json()


def test_expiring_one_user_leaves_the_others(client):
    sign_in(client, username="demo-b")
    theirs = client.cookies["sid"]
    sign_in(client)
    client.post("/control/user", json={"username": "demo-a", "expire": True})
    assert client.get("/cookie/orders").status_code == 302
    client.cookies.clear()
    client.cookies.set("sid", theirs)
    assert client.get("/cookie/orders").status_code == 200


def test_counts_each_users_attempts_and_visits(client):
    sign_in(client, password="nope")
    sign_in(client)
    client.get("/cookie/orders")
    assert user(client) == {"login_attempts": 2, "sessions": 1, "visits": {"/cookie/orders": 1}}
    assert user(client, "demo-b") == {"login_attempts": 0, "sessions": 0, "visits": {}}


def test_a_firewall_refuses_one_user(client):
    sign_in(client)
    client.post("/control/user", json={"username": "demo-a", "refuse": 403})
    assert client.get("/cookie/orders").status_code == 403
    client.post("/control/user", json={"username": "demo-a", "refuse": None})
    assert client.get("/cookie/orders").status_code == 200


def test_can_forget_a_user_for_a_moment(client):
    sign_in(client)
    client.post("/control/user", json={"username": "demo-a", "forget_times": 1})
    assert client.get("/cookie/orders").status_code == 302
    assert client.get("/cookie/orders").status_code == 200


def test_the_same_address_for_everyone(client):
    public = client.get("/same")
    assert public.status_code == 200
    assert "Welcome" in public.text
    assert "password" not in public.text
    r = sign_in(client, "same")
    assert (r.status_code, r.headers["location"]) == (302, "/same")
    private = client.get("/same").text
    assert "Your orders" in private
    assert "Sign out" in private
    assert "Products" in public.text and "Products" in private


def test_two_steps(client):
    first = client.get("/two-step/login").text
    assert 'name="username"' in first
    assert "password" not in first
    second = client.post("/two-step/user", data={"username": "demo-a"}).text
    assert 'type="password"' in second
    assert 'value="demo-a"' in second
    assert sign_in(client, "two-step").headers["location"] == "/two-step/orders"


def test_a_code_is_needed_after_the_password(client):
    page = sign_in(client, "codes")
    assert "sid" not in client.cookies
    assert len(re.findall("<input[^>]*maxlength", page.text)) == 6
    assert client.post("/codes/code", data={"username": "demo-a", "code": "000000"}).status_code == 401
    assert client.post("/codes/code", data={"username": "demo-a", "code": "123456"}).status_code == 302
    assert client.get("/codes/orders").status_code == 200


def test_a_form_in_a_frame_of_another_address(client):
    assert 'src="http://accounts.testsite:8000/framed/form"' in client.get("/framed/login").text
    form = client.get("/framed/form").text
    assert "<select" in form
    assert 'target="_top"' in form
    assert sign_in(client, "framed").status_code == 302
