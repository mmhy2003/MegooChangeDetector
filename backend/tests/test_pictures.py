from uuid import uuid4

import pytest
from sqlalchemy import select

from app.pictures import store
from app.pictures.models import Picture

JPEG = b"\xff\xd8\xff not really a picture"


@pytest.fixture(autouse=True)
def _folder(monkeypatch, tmp_path):
    monkeypatch.setattr(store, "folder", lambda: tmp_path)


async def test_pictures_need_sign_in(db, signed_in, other_client, clock):
    picture = await store.save(db, JPEG, (1280, 800), {}, clock())
    await db.commit()
    r = await signed_in.get(f"/api/pictures/{picture.id}")
    assert (r.status_code, r.content, r.headers["content-type"]) == (200, JPEG, "image/jpeg")
    assert r.headers["cache-control"] == "private, no-store"
    assert (await other_client.get(f"/api/pictures/{picture.id}")).status_code == 401


async def test_a_picture_that_is_gone(signed_in):
    assert (await signed_in.get(f"/api/pictures/{uuid4()}")).json()["detail"]["code"] == "not_found"


async def test_deleting(db, clock, tmp_path):
    picture = await store.save(db, JPEG, (1280, 800), {}, clock())
    await db.commit()
    assert len(list(tmp_path.iterdir())) == 1
    await store.delete(db, [picture.id])
    await db.commit()
    assert list(tmp_path.iterdir()) == []
    assert (await db.scalars(select(Picture))).all() == []
