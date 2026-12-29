import pytest
from fastapi.testclient import TestClient
from testsite.app import create_app


@pytest.fixture
def client():
    with TestClient(create_app()) as c:
        yield c


def test_what_it_is_told_to_be(client):
    more = {"type": "image/png", "headers": '{"x-is": "odd"}'}
    assert client.put("/control/media/a", params=more, content=b"0123456789").status_code == 204
    r = client.get("/media/a/avatar.png?sig=1", headers={"X-Key": "k"})
    assert (r.status_code, r.content, r.headers["content-type"], r.headers["x-is"]) == (200, b"0123456789", "image/png", "odd")
    (asked,) = client.get("/control/media/a").json()
    assert (asked["query"], asked["headers"]["x-key"], asked["sent"], asked["ended"]) == ("sig=1", "k", 10, True)
    assert client.get("/media/b").status_code == 404


def test_parts(client):
    client.put("/control/media/a", params={"size": 1000}, content=b"0123456789")
    r = client.get("/media/a", headers={"Range": "bytes=995-"})
    assert (r.status_code, r.content, r.headers["content-range"]) == (206, b"56789", "bytes 995-999/1000")
    client.put("/control/media/a", params={"jumps": False, "status": 200}, content=b"0123")
    r = client.get("/media/a", headers={"Range": "bytes=2-"})
    assert (r.status_code, r.content) == (200, b"0123")


def test_a_video(client):
    client.put("/control/media/v", params={"type": "video/webm"})
    assert client.get("/media/v").content[:4] == b"\x1a\x45\xdf\xa3"
