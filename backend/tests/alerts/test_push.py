import base64
import json
import logging
from datetime import timedelta
from uuid import uuid4

import http_ece
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from sqlalchemy import select, text

from app import cli, vault
from app.alerts.channel import GaveUp, TryLater, set_problem
from app.alerts.models import Alert, PushDevice, PushKeys
from app.alerts.push import UNREADABLE, Push
from app.config import get_settings
from tests.alerts.pretend import PretendService
from tests.test_account import PASSWORD, sign_in


def b64(data):
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


class Phone:
    """What a phone's browser keeps to itself, and what it gives to the app."""

    def __init__(self, service):
        self.id = uuid4().hex
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.auth = uuid4().bytes
        self.service = service

    @property
    def subscription(self):
        public = self.key.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
        endpoint = f"{self.service.address}/push/{self.id}"
        return {
            "endpoint": endpoint,
            "p256dh": b64(public),
            "auth": b64(self.auth),
            "name": "Chrome on Android",
        }

    @property
    def requests(self):
        return [r for r in self.service.requests if r.path == f"/push/{self.id}"]

    @property
    def messages(self):
        opened = [
            http_ece.decrypt(r.body, private_key=self.key, auth_secret=self.auth) for r in self.requests
        ]
        return [json.loads(message) for message in opened]


@pytest.fixture
def statuses():
    """What the push service answers, for each phone."""
    return {}


@pytest.fixture
def service(statuses):
    def answer(request):
        status, headers = statuses.get(request.path.split("/")[-1], (201, {}))
        return status, headers, b""

    service = PretendService(answer)
    yield service
    service.stop()


@pytest.fixture(autouse=True)
def _allow_http(monkeypatch):
    settings = get_settings().model_copy(update={"push_allow_http": True})
    monkeypatch.setattr("app.alerts.push.get_settings", lambda: settings)


@pytest.fixture
def add_phone(service, signed_in):
    async def add_phone(client=None):
        phone = Phone(service)
        r = await (client or signed_in).post("/api/push/devices", json=phone.subscription)
        assert r.status_code == 201, r.text
        return phone

    return add_phone


@pytest.fixture
def push(sessions, clock):
    return Push(sessions, clock)


@pytest.fixture
def alert(clock, watch):
    return Alert(
        id=uuid4(),
        kind="change",
        watch_id=watch.id,
        title="Order 4821",
        body="Date: 1 → 2",
        path="/changes/7",
        created_at=clock(),
    )


async def devices(client):
    return (await client.get("/api/push/devices")).json()


async def test_an_alert_arrives_and_only_the_phone_can_read_it(
    push, add_phone, alert, signed_in, sessions, clock
):
    async with sessions() as db:
        assert not await push.is_ready(db)
    phone = await add_phone()
    async with sessions() as db:
        assert await push.is_ready(db)
    await signed_in.patch("/api/account", json={"app_address": "https://megoo.example.com"})
    await push.send(alert)
    assert phone.messages == [
        {"id": str(alert.id), "title": "Order 4821", "body": "Date: 1 → 2", "path": "/changes/7"}
    ]
    (request,) = phone.requests
    assert b"Order" not in request.body
    assert request.headers["ttl"] == "86400"
    assert request.headers["urgency"] == "high"
    assert request.headers["topic"] == alert.id.hex
    claims = request.headers["authorization"].split("t=")[1].split(",")[0].split(".")[1]
    claims = json.loads(base64.urlsafe_b64decode(claims + "=="))
    assert claims["sub"] == "https://megoo.example.com"
    assert claims["aud"] == phone.service.address
    assert (await devices(signed_in))[0]["last_sent_at"] == clock().isoformat().replace("+00:00", "Z")


async def test_the_key_stays_the_same(signed_in):
    keys = {(await signed_in.get("/api/push/key")).json()["key"] for _ in range(3)}
    (key,) = keys
    assert len(base64.urlsafe_b64decode(key + "==")) == 65


async def test_the_private_key_needs_the_vault(signed_in, db, monkeypatch):
    await signed_in.get("/api/push/key")
    keys = await db.scalar(select(PushKeys))
    settings = get_settings().model_copy(
        update={"encryption_key": "another key that is long enough, 0123456789"}
    )
    monkeypatch.setattr(vault, "get_settings", lambda: settings)
    with pytest.raises(vault.VaultError):
        vault.unseal(keys.private)


@pytest.mark.parametrize("status", [404, 410])
async def test_a_device_that_is_gone_is_removed(push, add_phone, alert, statuses, signed_in, status):
    gone, there = await add_phone(), await add_phone()
    statuses[gone.id] = (status, {})
    await push.send(alert)
    assert len(there.messages) == 1
    assert len(await devices(signed_in)) == 1
    statuses[there.id] = (status, {})
    with pytest.raises(GaveUp, match="No device receives alerts any more"):
        await push.send(alert)
    assert await devices(signed_in) == []


@pytest.mark.parametrize(
    ("status", "headers", "after"),
    [(429, {"Retry-After": "120"}, timedelta(minutes=2)), (429, {}, None), (500, {}, None), (503, {}, None)],
)
async def test_a_service_in_trouble_is_tried_later(push, add_phone, alert, statuses, status, headers, after):
    phone = await add_phone()
    statuses[phone.id] = (status, headers)
    with pytest.raises(TryLater) as caught:
        await push.send(alert)
    assert caught.value.after == after


async def test_no_answer_is_tried_later(push, add_phone, alert, service):
    await add_phone()
    service.stop()
    with pytest.raises(TryLater):
        await push.send(alert)


@pytest.mark.parametrize("status", [400, 401, 403, 413])
async def test_a_refusal_is_final(push, add_phone, alert, statuses, status, caplog):
    phone = await add_phone()
    statuses[phone.id] = (status, {})
    with pytest.raises(GaveUp):
        await push.send(alert)
    assert str(status) in caplog.text
    assert phone.id not in caplog.text


async def test_long_texts_are_shortened(push, add_phone, alert):
    phone = await add_phone()
    alert.body = "👨‍👩‍👧" * 1700
    await push.send(alert)
    (message,) = phone.messages
    assert message["body"].endswith("👨‍👩‍👧…")
    assert len(json.dumps(message, ensure_ascii=False).encode()) <= 3000


async def test_devices(signed_in, add_phone, other_client):
    await add_phone()
    await sign_in(other_client)
    phone = await add_phone(other_client)
    listed = await devices(other_client)
    assert [set(d) for d in listed] == [{"id", "name", "created_at", "last_sent_at", "this_one"}] * 2
    assert sorted(d["this_one"] for d in listed) == [False, True]
    await other_client.post("/api/push/devices", json=phone.subscription | {"name": "Phone"})  # the same one
    assert sorted(d["name"] for d in await devices(signed_in)) == ["Chrome on Android", "Phone"]


async def test_sending_a_test(signed_in, add_phone, statuses):
    phone = await add_phone()
    ((id),) = [d["id"] for d in await devices(signed_in)]
    assert (await signed_in.post(f"/api/push/devices/{id}/test")).status_code == 204
    assert phone.messages[0]["title"] == "Change Detector"
    assert phone.messages[0]["path"] == "/settings/alerts"
    statuses[phone.id] = (410, {})
    r = await signed_in.post(f"/api/push/devices/{id}/test")
    assert (r.status_code, r.json()["detail"]["code"]) == (409, "not_delivered")
    assert (await signed_in.delete(f"/api/push/devices/{uuid4()}")).status_code == 404


async def test_removing_a_device(signed_in, add_phone):
    await add_phone()
    (device,) = await devices(signed_in)
    assert (await signed_in.delete(f"/api/push/devices/{device['id']}")).status_code == 204
    assert await devices(signed_in) == []


async def test_signing_out_ends_the_alerts_of_this_device(signed_in, other_client, add_phone):
    await add_phone()
    await sign_in(other_client)
    await add_phone(other_client)
    await other_client.post("/api/account/sign-out")
    assert [d["this_one"] for d in await devices(signed_in)] == [True]


async def test_changing_the_password_ends_the_alerts_of_other_devices(signed_in, other_client, add_phone):
    await add_phone()
    await sign_in(other_client)
    await add_phone(other_client)
    body = {"current": PASSWORD, "new": "a brand new password"}
    await signed_in.post("/api/account/password", json=body)
    assert [d["this_one"] for d in await devices(signed_in)] == [True]


async def test_resetting_the_password_ends_all_alerts(signed_in, add_phone, monkeypatch, db):
    await add_phone()
    monkeypatch.setattr(cli, "getpass", lambda _: "a brand new password")
    assert await cli.run("reset-password") == 0
    assert (await db.scalars(select(PushDevice))).all() == []


async def test_someone_who_only_reads_alerts_keeps_getting_them(push, add_phone, alert, other_client, clock):
    phone = await add_phone()
    clock.advance(days=91)
    await sign_in(other_client)  # which clears away old sign-ins
    await push.send(alert)
    assert len(phone.messages) == 1


async def test_endpoints_stay_private(push, signed_in, add_phone, alert, statuses, caplog, db):
    caplog.set_level(logging.DEBUG)
    phone = await add_phone()
    for status in (201, 429, 403):
        statuses[phone.id] = (status, {})
        try:
            await push.send(alert)
        except (TryLater, GaveUp) as error:
            assert phone.id not in str(error)
    listed = (await signed_in.get("/api/push/devices")).text
    ours = "\n".join(r.getMessage() for r in caplog.records if not r.name.startswith("sqlalchemy"))
    assert phone.id not in listed + ours
    assert phone.id in str((await db.execute(text("SELECT endpoint FROM push_device"))).all())


async def test_only_secure_push_services(signed_in, service, monkeypatch):
    monkeypatch.setattr("app.alerts.push.get_settings", get_settings)
    subscription = Phone(service).subscription
    for endpoint in (subscription["endpoint"], "ftp://x/", "nonsense", "https:///"):
        r = await signed_in.post("/api/push/devices", json=subscription | {"endpoint": endpoint})
        assert (r.status_code, r.json()["detail"]["code"]) == (422, "unusable_device"), endpoint
    r = await signed_in.post(
        "/api/push/devices", json=subscription | {"endpoint": "https://push.example.com/1"}
    )
    assert r.status_code == 201
    for broken in ({"p256dh": "AAAA"}, {"auth": "AAAA"}, {"p256dh": "%%"}):
        r = await signed_in.post(
            "/api/push/devices", json=subscription | {"endpoint": "https://p.example.com/"} | broken
        )
        assert r.json()["detail"]["code"] == "unusable_device", broken


async def problem_shown(client):
    return (await client.get("/api/alerts/channels")).json()["push"]["problem"]


async def test_a_solved_problem_goes_at_once(signed_in, add_phone, db, clock):
    """And not only with the next alert, which can be weeks away."""
    for solve in ("turn on", "test"):
        await set_problem(db, "push", "No device receives alerts any more.", clock())
        await db.commit()
        assert await problem_shown(signed_in)
        if solve == "turn on":
            await add_phone()
        else:
            (device,) = await devices(signed_in)
            assert (await signed_in.post(f"/api/push/devices/{device['id']}/test")).status_code == 204
        assert await problem_shown(signed_in) is None


@pytest.mark.parametrize(
    ("app_address", "sender"),
    [
        ("https://megoo.example.com:8443", "https://megoo.example.com"),
        ("http://192.168.1.5:8080", "https://localhost"),
        ("https://megoo", "https://localhost"),
        ("https://[2001:db8::1]", "https://localhost"),
        ("https://my-nas.local", "https://my-nas.local"),
        (None, "https://localhost"),
    ],
)
async def test_every_app_address_works(push, add_phone, alert, signed_in, service, app_address, sender):
    """The library refuses to send with some senders, such as one with a port."""
    phone = await add_phone()
    assert (await signed_in.patch("/api/account", json={"app_address": app_address})).status_code == 200
    await push.send(alert)
    assert len(phone.messages) == 1
    token = service.requests[-1].headers["authorization"].split("t=")[1].split(",")[0]
    claims = token.split(".")[1]
    assert json.loads(base64.urlsafe_b64decode(claims + "=" * (-len(claims) % 4)))["sub"] == sender


@pytest.fixture
def new_encryption_key(monkeypatch):
    """Such as after restoring the database on a new server."""

    def new_encryption_key():
        settings = get_settings().model_copy(update={"encryption_key": "a different key " * 3})
        monkeypatch.setattr("app.vault.get_settings", lambda: settings)

    return new_encryption_key


async def test_keys_that_cannot_be_read_any_more(push, add_phone, alert, signed_in, new_encryption_key):
    await add_phone()
    old = (await signed_in.get("/api/push/key")).json()["key"]
    new_encryption_key()
    with pytest.raises(GaveUp) as caught:
        await push.send(alert)
    assert caught.value.reason == UNREADABLE
    (device,) = await devices(signed_in)
    r = await signed_in.post(f"/api/push/devices/{device['id']}/test")
    assert (r.status_code, r.json()["detail"]["message"]) == (409, UNREADABLE)

    # Turning alerts on asks for the key first. The old devices only work with the old one.
    assert (await signed_in.get("/api/push/key")).json()["key"] != old
    assert await devices(signed_in) == []
    phone = await add_phone()
    await push.send(alert)
    assert len(phone.messages) == 1


async def test_a_test_during_an_outage(signed_in, add_phone, statuses):
    phone = await add_phone()
    statuses[phone.id] = (503, {})
    (device,) = await devices(signed_in)
    r = await signed_in.post(f"/api/push/devices/{device['id']}/test")
    message = "The push service isn't answering at the moment. Try again in a minute."
    assert r.json()["detail"] == {"code": "not_delivered", "message": message}


async def test_removing_the_last_device_is_no_problem(push, add_phone, alert, signed_in, db, clock):
    await add_phone()
    await set_problem(db, "push", "The push services couldn't be reached.", clock())
    await db.commit()
    (device,) = await devices(signed_in)
    await signed_in.delete(f"/api/push/devices/{device['id']}")
    assert await problem_shown(signed_in) is None
    with pytest.raises(GaveUp) as caught:  # an alert that was still on its way
        await push.send(alert)
    assert caught.value.by_user
