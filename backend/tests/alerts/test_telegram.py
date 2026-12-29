import asyncio
import json
import logging
import time
from datetime import timedelta
from uuid import uuid4

import asyncpg
import pytest
from sqlalchemy import func, select, update

from app.alerts.bot import Bot
from app.alerts.channel import GaveUp, TryLater, set_problem
from app.alerts.models import Alert, ChannelProblem, TelegramBot
from app.alerts.telegram import Telegram
from app.changes.models import Change
from app.config import get_settings
from app.watches.models import Watch
from tests.alerts.pretend import PretendService

TOKEN = "123456:AAbbCCddEEffGGhhIIjjKKllMMnnOOppQQr"
OTHER_TOKEN = "654321:" + "z" * 35
ME, STRANGER = 4242, 666


class PretendTelegram:
    """Answers like api.telegram.org, for one bot."""

    def __init__(self):
        self.updates = []
        self.patience = 0.05  # how long a question about updates stays open
        self.answers = {}  # method -> what to answer instead, once each
        self.service = PretendService(self._answer)
        self.address = self.service.address

    def _answer(self, request):
        _, bot, method = request.path.split("/")
        if self.answers.get(method):
            return self._error(*self.answers[method].pop(0))
        if bot not in (f"bot{TOKEN}", f"bot{OTHER_TOKEN}"):
            return self._error(401, "Unauthorized")
        if method == "getUpdates":
            offset = request.json.get("offset", 0)
            new = [u for u in self.updates if u["update_id"] >= offset]
            if not new:
                time.sleep(self.patience)
            return self._ok(new)
        if method == "getMe":
            return self._ok({"id": 1, "is_bot": True, "first_name": "Megoo", "username": "my_megoo_bot"})
        return self._ok({"message_id": 7} if method == "sendMessage" else True)

    def _ok(self, result):
        return 200, {"Content-Type": "application/json"}, json.dumps({"ok": True, "result": result}).encode()

    def _error(self, status, description, **parameters):
        body = {"ok": False, "error_code": status, "description": description, "parameters": parameters}
        return status, {"Content-Type": "application/json"}, json.dumps(body).encode()

    def calls(self, method):
        return [r.json for r in self.service.requests if r.path.endswith(f"/{method}")]

    def _add(self, **update):
        self.updates.append({"update_id": 100 + len(self.updates), **update})

    def writes(self, text, chat=ME, kind="private"):
        who = {"id": chat, "first_name": "Sam", "last_name": "Lee", "username": "samlee"}
        self._add(message={"message_id": 1, "chat": {"id": chat, "type": kind}, "from": who, "text": text})

    def taps(self, data, chat=ME, buttons=()):
        message = {"message_id": 7, "chat": {"id": chat, "type": "private"}}
        message["reply_markup"] = {"inline_keyboard": [[button] for button in buttons]}
        self._add(callback_query={"id": "q1", "from": {"id": chat}, "message": message, "data": data})


@pytest.fixture
def service():
    service = PretendTelegram()
    yield service
    service.service.stop()


@pytest.fixture
def channel(service, sessions, clock):
    return Telegram(sessions, clock, service.address)


@pytest.fixture
def app_client(signed_in, app, channel):
    app.state.channels = {"telegram": channel}
    return signed_in


@pytest.fixture
async def bot(channel, sessions, clock, db):
    bot = Bot(sessions, clock, channel, db.bind, pause=0.02)
    task = asyncio.create_task(bot.run())
    yield bot
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)


async def until(condition, seconds=5):
    async with asyncio.timeout(seconds):
        while not (value := await condition()):
            await asyncio.sleep(0.02)
        return value


async def status(client):
    return (await client.get("/api/telegram")).json()


@pytest.fixture
def link(app_client, service, bot):
    """Connects the bot with my chat."""

    async def link():
        assert (await app_client.put("/api/telegram", json={"token": TOKEN})).status_code == 200
        service.writes(f"/start {(await status(app_client))['link'].split('=')[1]}")
        await until(lambda: is_state(app_client, "asking"))
        assert (await app_client.post("/api/telegram/confirm", json={"yes": True})).status_code == 204
        service.service.requests.clear()

    return link


async def is_state(client, state):
    return (await status(client))["state"] == state


async def handled(service, sessions):
    """The bot has seen everything."""

    async def seen():
        async with sessions() as db:
            return await db.scalar(select(TelegramBot.last_update)) == service.updates[-1]["update_id"]

    await until(seen)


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


@pytest.fixture
async def heard():
    """What open screens are told."""
    messages = []
    connection = await asyncpg.connect(get_settings().database_url.replace("+asyncpg", ""))
    await connection.add_listener("megoo", lambda *message: messages.append(message[-1]))
    yield messages
    await connection.close()


# Connecting


async def test_connecting_from_start_to_end(app_client, service, bot, sessions, channel):
    assert await status(app_client) == {"state": "off", "bot": None, "link": None, "who": None}
    r = await app_client.put("/api/telegram", json={"token": f" {TOKEN}\n"})
    assert (r.json()["state"], r.json()["bot"]) == ("waiting", "my_megoo_bot")
    link = r.json()["link"]
    assert link.startswith("https://t.me/my_megoo_bot?start=")
    async with sessions() as db:
        assert not await channel.is_ready(db)

    service.writes(f"/start {link.split('=')[1]}")
    await until(lambda: is_state(app_client, "asking"))
    assert (await status(app_client))["who"] == "Sam Lee (@samlee)"
    assert (await app_client.post("/api/telegram/confirm", json={"yes": True})).status_code == 204
    assert (await status(app_client))["state"] == "linked"
    async with sessions() as db:
        assert await channel.is_ready(db)
    last = service.calls("sendMessage")[-1]
    assert (last["chat_id"], last["text"]) == (ME, "Connected. Alerts from Change Detector will arrive here.")


async def test_that_is_not_me(app_client, service, bot, sessions):
    first = (await app_client.put("/api/telegram", json={"token": TOKEN})).json()["link"]
    service.writes(f"/start {first.split('=')[1]}", chat=STRANGER)
    await until(lambda: is_state(app_client, "asking"))
    await app_client.post("/api/telegram/confirm", json={"yes": False})
    now = await status(app_client)
    assert (now["state"], now["who"]) == ("waiting", None)
    assert now["link"] != first


@pytest.mark.parametrize("text", ["/start", "/start wrong", "hello", "/start موعد", ""])
async def test_other_messages_get_no_answer(app_client, service, bot, sessions, text):
    await app_client.put("/api/telegram", json={"token": TOKEN})
    service.writes(text, chat=STRANGER)
    await handled(service, sessions)
    assert (await status(app_client))["state"] == "waiting"
    assert service.calls("sendMessage") == []


async def test_the_link_works_for_15_minutes(app_client, service, bot, sessions, clock):
    old = (await app_client.put("/api/telegram", json={"token": TOKEN})).json()["link"]
    clock.advance(minutes=16)
    service.writes(f"/start {old.split('=')[1]}")
    await handled(service, sessions)
    now = await status(app_client)
    assert now["state"] == "waiting"
    assert now["link"] != old


async def test_groups_cannot_be_connected(app_client, service, bot, sessions):
    link = (await app_client.put("/api/telegram", json={"token": TOKEN})).json()["link"]
    service.writes(f"/start {link.split('=')[1]}", kind="group")
    await handled(service, sessions)
    assert (await status(app_client))["state"] == "waiting"


@pytest.mark.parametrize("token", ["123456:" + "x" * 35, "nonsense", "", "1/../../x:" + "y" * 35])
async def test_a_wrong_token(app_client, token):
    r = await app_client.put("/api/telegram", json={"token": token})
    assert (r.status_code, r.json()["detail"]["code"]) == (422, "unknown_token")
    assert (await status(app_client))["state"] == "off"


async def test_telegram_cannot_be_reached(app_client, service):
    service.service.stop()
    r = await app_client.put("/api/telegram", json={"token": TOKEN})
    assert (r.status_code, r.json()["detail"]["code"]) == (503, "telegram_unreachable")
    assert TOKEN not in r.text


async def test_disconnecting(app_client, link, db):
    await link()
    assert (await app_client.delete("/api/telegram")).status_code == 204
    assert (await status(app_client))["state"] == "off"
    assert await db.scalar(select(func.count()).select_from(TelegramBot)) == 0


# Sending


async def test_an_alert_about_a_change(link, channel, service, alert, watch):
    await link()
    await channel.send(alert)
    (message,) = service.calls("sendMessage")
    assert (message["chat_id"], message["parse_mode"]) == (ME, "HTML")
    assert message["text"] == "<b>Order 4821</b>\nDate: 1 → 2"
    assert message["link_preview_options"] == {"is_disabled": True}
    assert message["reply_markup"]["inline_keyboard"] == [
        [{"text": "Open page", "url": "https://x.com"}, {"text": "Pause", "callback_data": f"p:{watch.id}"}]
    ]


async def test_an_alert_about_an_api(link, channel, service, alert, watch, db):
    await link()
    pause = {"text": "Pause", "callback_data": f"p:{watch.id}"}
    plain = {"method": "GET", "body": "", "headers": [], "params": []}
    for request, buttons in (
        (plain, [{"text": "Open address", "url": "https://x.com"}, pause]),
        (plain | {"headers": ["Authorization"]}, [pause]),
        (plain | {"method": "POST"}, [pause]),
    ):
        await db.execute(update(Watch).values(kind="api", request=request))
        await db.commit()
        # The second time without buttons that Telegram may not like. Then the address is in the text.
        service.answers["sendMessage"] = [(400, "Bad Request: BUTTON_URL_INVALID")] * (len(buttons) - 1)
        await channel.send(alert)
        assert service.calls("sendMessage")[-len(buttons)]["reply_markup"]["inline_keyboard"] == [buttons]
        assert ("https://x.com" in service.calls("sendMessage")[-1]["text"]) == (len(buttons) == 2)


async def test_an_alert_about_a_problem(link, channel, service, alert, watch, app_client):
    await link()
    alert.kind, alert.path = "problem", f"/watches/{watch.id}"
    await channel.send(alert)
    assert "reply_markup" not in service.calls("sendMessage")[-1]  # where the app is, isn't known
    await app_client.patch("/api/account", json={"app_address": "https://megoo.example.com"})
    await channel.send(alert)
    assert service.calls("sendMessage")[-1]["reply_markup"]["inline_keyboard"] == [
        [{"text": "See the watch", "url": f"https://megoo.example.com/watches/{watch.id}"}]
    ]


async def test_special_characters(link, channel, service, alert):
    await link()
    alert.title, alert.body = 'A<b> & "C"', "موعد: 1 → 2 👍 <script>&amp;"
    await channel.send(alert)
    assert service.calls("sendMessage")[-1]["text"] == (
        '<b>A&lt;b&gt; &amp; "C"</b>\nموعد: 1 → 2 👍 &lt;script&gt;&amp;amp;'
    )


async def test_long_texts(link, channel, service, alert):
    await link()
    alert.body = "👍&" * 10_000
    await channel.send(alert)
    text = service.calls("sendMessage")[-1]["text"]
    seen = text.replace("&amp;", "&").removeprefix("<b>Order 4821</b>\n")
    assert seen.endswith("…")
    assert set(seen) == {"👍", "&", "…"}
    assert 3900 < len(seen.encode("utf-16-le")) / 2 <= 4000


async def test_an_address_that_telegram_does_not_like(link, channel, service, alert, watch):
    await link()
    service.answers["sendMessage"] = [
        (400, "Bad Request: inline keyboard button URL 'http://nas/' is invalid")
    ]
    await channel.send(alert)
    message = service.calls("sendMessage")[-1]
    assert message["text"].endswith("\n\nhttps://x.com")
    assert message["reply_markup"]["inline_keyboard"] == [
        [{"text": "Pause", "callback_data": f"p:{watch.id}"}]
    ]


@pytest.mark.parametrize(
    ("status_code", "description", "reason"),
    [
        (401, "Unauthorized", "Telegram doesn't accept the bot's token any more."),
        (
            403,
            "Forbidden: bot was blocked by the user",
            "The bot can't write to you. Unblock it in Telegram.",
        ),
        (400, "Bad Request: chat not found", "The bot can't write to you. Connect Telegram again."),
    ],
)
async def test_what_the_user_has_to_solve(link, channel, service, alert, status_code, description, reason):
    await link()
    service.answers["sendMessage"] = [(status_code, description)] * 2
    with pytest.raises(GaveUp) as caught:
        await channel.send(alert)
    assert caught.value.reason == reason


async def test_what_passes_by_itself(link, channel, service, alert):
    await link()
    service.answers["sendMessage"] = [(500, "Internal"), (502, "Bad gateway")]
    for _ in range(2):
        with pytest.raises(TryLater):
            await channel.send(alert)


async def test_waits_as_long_as_telegram_asks(link, channel, service, alert):
    await link()
    plain = service._error
    service._error = lambda status, text: plain(status, text, retry_after=33)
    service.answers["sendMessage"] = [(429, "Too Many Requests: retry after 33")]
    with pytest.raises(TryLater) as caught:
        await channel.send(alert)
    assert caught.value.after == timedelta(seconds=33)


async def test_sending_a_test(link, app_client, service):
    await link()
    assert (await app_client.post("/api/telegram/test")).status_code == 204
    text = "<b>Change Detector</b>\nThis is a test. Alerts arrive here."
    assert service.calls("sendMessage")[-1]["text"] == text
    service.answers["sendMessage"] = [(403, "Forbidden: bot was blocked by the user")]
    r = await app_client.post("/api/telegram/test")
    assert r.json()["detail"] == {
        "code": "not_delivered",
        "message": "The bot can't write to you. Unblock it in Telegram.",
    }


# What the user does in the chat


async def is_paused(sessions, watch):
    async with sessions() as db:
        return await db.scalar(select(Watch.paused).where(Watch.id == watch.id))


async def test_pause_and_resume(link, service, watch, sessions):
    await link()
    for data, paused, answer, button in [("p", True, "Paused", "Resume"), ("r", False, "Resumed", "Pause")]:
        service.taps(f"{data}:{watch.id}")
        await until(lambda: asyncio.sleep(0, len(service.calls("editMessageReplyMarkup"))))
        assert await is_paused(sessions, watch) is paused
        assert service.calls("answerCallbackQuery")[-1] == {"callback_query_id": "q1", "text": answer}
        edited = service.calls("editMessageReplyMarkup")[-1]
        assert [b["text"] for b in edited["reply_markup"]["inline_keyboard"][0]] == ["Open page", button]
        service.service.requests.clear()


@pytest.fixture
async def judged_change(db, watch, clock):
    """AI has decided to alert about it."""
    by_ai = {"verdict": "alert", "wish": "w", "model_name": "Luna"}
    change = Change(watch_id=watch.id, found_at=clock(), description="d", texts=[], **by_ai)
    db.add(change)
    await db.commit()
    return change


async def test_not_useful(link, service, judged_change, sessions, channel, alert, watch):
    await link()
    alert.change_id = judged_change.id
    await channel.send(alert)
    rows = service.calls("sendMessage")[-1]["reply_markup"]["inline_keyboard"]
    button = {"text": "Not useful", "callback_data": f"n:{judged_change.id}"}
    assert [b["text"] for b in rows[0]] == ["Open page", "Pause"] and rows[1] == [button]

    async def edited(n):
        await until(lambda: asyncio.sleep(0, len(service.calls("editMessageReplyMarkup")) == n))
        return service.calls("editMessageReplyMarkup")[-1]["reply_markup"]["inline_keyboard"]

    service.taps(f"p:{watch.id}", buttons=[button])  # leaves the other button alone
    rows = await edited(1)
    assert [b["text"] for b in rows[0]] == ["Open page", "Resume"] and rows[1] == [button]
    service.taps(button["callback_data"], buttons=[button])
    assert len(await edited(2)) == 1
    assert service.calls("answerCallbackQuery")[-1]["text"] == "Thanks. AI will remember that."
    async with sessions() as db:
        assert (await db.get(Change, judged_change.id)).feedback == "not_useful"


async def test_not_useful_from_a_stranger_or_too_late(link, service, judged_change, sessions, db):
    await link()
    service.taps(f"n:{judged_change.id}", chat=STRANGER)
    await handled(service, sessions)
    async with sessions() as session:
        assert (await session.get(Change, judged_change.id)).feedback is None
    await db.delete(judged_change)
    await db.commit()
    service.taps(f"n:{judged_change.id}")
    await until(lambda: asyncio.sleep(0, service.calls("answerCallbackQuery")))
    assert service.calls("answerCallbackQuery")[-1]["text"] == "This change doesn't exist any more."


async def test_only_what_ai_decided_can_be_corrected(link, service, judged_change, channel, alert, db):
    await link()
    judged_change.verdict = "failed"
    await db.commit()
    alert.change_id = judged_change.id
    await channel.send(alert)
    assert len(service.calls("sendMessage")[-1]["reply_markup"]["inline_keyboard"]) == 1


async def test_strangers_cannot_do_anything(link, service, watch, sessions):
    await link()
    service.taps(f"p:{watch.id}", chat=STRANGER)
    service.writes("/start", chat=STRANGER)
    service.writes("hello", chat=ME)
    await handled(service, sessions)
    assert not await is_paused(sessions, watch)
    sent = [r.path.split("/")[-1] for r in service.service.requests]
    assert set(sent) == {"getUpdates"}


@pytest.mark.parametrize("data", ["p:nonsense", "x:1", "", "p:00000000-0000-0000-0000-000000000000"])
async def test_taps_that_make_no_sense(link, service, sessions, data):
    await link()
    service.taps(data)
    await handled(service, sessions)
    await until(lambda: asyncio.sleep(0, service.calls("answerCallbackQuery")))


# Listening


async def test_updates_are_not_handled_twice(link, service, watch, sessions, channel, clock, db, bot):
    await link()
    service.taps(f"p:{watch.id}")
    await until(lambda: asyncio.sleep(0, service.calls("editMessageReplyMarkup")))
    service.service.requests.clear()
    second = asyncio.create_task(Bot(sessions, clock, channel, db.bind, pause=0.02).run())
    await asyncio.sleep(0.4)
    second.cancel()
    assert service.calls("answerCallbackQuery") == []
    assert {c["offset"] for c in service.calls("getUpdates")} == {service.updates[-1]["update_id"] + 1}


async def test_a_new_token_while_waiting_for_news(link, service, app_client):
    service.patience = 2
    await link()
    await until(lambda: asyncio.sleep(0, service.calls("getUpdates")))
    await app_client.put("/api/telegram", json={"token": OTHER_TOKEN})

    async def asked_the_new_one():
        return [r for r in service.service.requests if r.path == f"/bot{OTHER_TOKEN}/getUpdates"]

    (first, *_) = await until(asked_the_new_one, seconds=1)
    assert "offset" not in first.json  # updates of another bot are counted differently


async def test_news_of_the_bot_before(link, service, app_client, sessions, watch, bot):
    """It arrives while the user is already setting up another bot."""
    await link()
    async with sessions() as db:
        before = await db.scalar(select(TelegramBot.setup))
    await app_client.put("/api/telegram", json={"token": OTHER_TOKEN})
    service.taps(f"p:{watch.id}")
    assert not await bot._handle(before, service.updates[-1])
    assert not await is_paused(sessions, watch)


async def test_something_unexpected_does_not_block_the_rest(link, service, watch, sessions):
    await link()
    service._add(message={"text": "/start x", "chat": "not what it should be"})
    service._add(callback_query={"id": "q0", "data": None})
    service._add(something_new={})
    service.taps(f"p:{watch.id}")
    await until(lambda: is_paused(sessions, watch))


async def test_pausing_a_page_whose_address_telegram_refuses(link, service, watch):
    await link()
    service.answers["editMessageReplyMarkup"] = [(400, "Bad Request: inline keyboard button URL is invalid")]
    service.taps(f"p:{watch.id}")
    await until(lambda: asyncio.sleep(0, len(service.calls("editMessageReplyMarkup")) == 2))
    markup = service.calls("editMessageReplyMarkup")[-1]["reply_markup"]
    assert markup["inline_keyboard"] == [[{"text": "Resume", "callback_data": f"r:{watch.id}"}]]


async def test_the_app_is_told(app_client, service, bot, heard):
    """So that an open screen asks "Is this you?" by itself."""
    link = (await app_client.put("/api/telegram", json={"token": TOKEN})).json()["link"]
    heard.clear()
    service.writes(f"/start {link.split('=')[1]}")
    await until(lambda: asyncio.sleep(0, heard))
    assert json.loads(heard[0]) == {"kind": "telegram", "id": None}


async def test_only_one_listens(link, service, sessions, clock, channel, db):
    await link()
    running = [
        asyncio.create_task(Bot(sessions, clock, channel, db.bind, pause=0.02).run()) for _ in range(3)
    ]
    service.service.requests.clear()
    await asyncio.sleep(0.5)
    for task in running:
        task.cancel()
    assert 1 < len(service.calls("getUpdates")) < 14  # one every 0.05 s at most, and not three


async def test_a_bot_that_is_used_elsewhere(link, service, sessions, app_client):
    await link()
    service.answers["getUpdates"] = [(409, "Conflict: terminated by other getUpdates request")]

    async def shown():
        async with sessions() as db:
            return await db.scalar(select(ChannelProblem.problem).where(ChannelProblem.channel == "telegram"))

    problem = "This bot is used by another program. Make a new one for Change Detector."
    assert await until(shown) == problem


async def test_a_problem_from_before_the_app_was_renamed_goes_away(link, sessions, db, clock):
    await link()
    await set_problem(
        db, "telegram", "This bot is used by another program. Make a new one for Megoo.", clock()
    )
    await db.commit()

    async def gone():
        async with sessions() as db:
            return await db.scalar(select(ChannelProblem.problem)) is None

    assert await until(gone)


async def test_the_token_stays_private(app_client, link, service, channel, alert, caplog, db):
    caplog.set_level(logging.DEBUG)
    await link()
    await channel.send(alert)
    service.answers["sendMessage"] = [(500, "x")]
    with pytest.raises(TryLater) as caught:
        await channel.send(alert)
    service.service.stop()
    with pytest.raises(TryLater) as later:
        await channel.send(alert)
    seen = [caplog.text, str(caught.value), repr(later.value), (await app_client.get("/api/telegram")).text]
    seen += [(await app_client.post("/api/telegram/test")).text]
    secret = TOKEN.split(":")[1]
    assert not [text for text in seen if secret in text]
    stored = await db.scalar(select(TelegramBot.token))
    assert secret.encode() not in stored


async def test_a_test_that_arrives_solves_the_problem(link, app_client, db, clock):
    await link()
    await set_problem(db, "telegram", "The bot can't write to you.", clock())
    await db.commit()
    assert (await app_client.post("/api/telegram/test")).status_code == 204
    assert (await app_client.get("/api/alerts/channels")).json()["telegram"]["problem"] is None


async def test_disconnecting_with_an_alert_on_its_way(link, app_client, channel, alert):
    await link()
    await app_client.delete("/api/telegram")
    with pytest.raises(GaveUp) as caught:
        await channel.send(alert)
    assert caught.value.by_user


async def test_an_alert_about_a_login(link, channel, service, alert, app_client):
    await link()
    alert.kind, alert.watch_id, alert.path = "sign_in", None, "/logins/7/sign-in"
    await channel.send(alert)
    assert "reply_markup" not in service.calls("sendMessage")[-1]
    await app_client.patch("/api/account", json={"app_address": "https://megoo.example.com"})
    await channel.send(alert)
    assert service.calls("sendMessage")[-1]["reply_markup"]["inline_keyboard"] == [
        [{"text": "Sign in", "url": "https://megoo.example.com/logins/7/sign-in"}]
    ]
