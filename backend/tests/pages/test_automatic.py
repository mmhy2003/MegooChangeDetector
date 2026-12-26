"""Sign in for me, with the real browser and the test site."""

import asyncio

import pytest
from sqlalchemy import text, update

from app.alerts.models import Alert
from app.changes.models import Change
from app.jobs import queue
from app.logins.job import Tries
from app.logins.models import Login
from tests.pages.logins import PASSWORD, SITE
from tests.pages.test_checks_with_login import _folder, preview, push, sessions, setup  # noqa: F401


async def turn_on(s, password=PASSWORD):
    body = {"username": s.person.name, "password": password}
    r = await s.client.put(f"/api/logins/{s.login}/automatic", json=body)
    assert r.status_code == 202, r.text
    async with s.sessions.begin() as db:
        job = await queue.take(db, s.clock(), ["try_sign_in"])
    await Tries(s.sessions, s.chrome, s.clock).run(job)
    return await login(s)


async def login(s):
    return (await s.client.get(f"/api/logins/{s.login}")).json()


async def attempts(s):
    return (await s.person.seen_by_site())["login_attempts"]


@pytest.mark.parametrize("kind", ["cookie", "local", "two-step", "same"])
async def test_turning_it_on_and_recovering_from_an_expiry(setup, kind):  # noqa: F811
    s = await setup("cookie" if kind == "two-step" else kind, watches=2)
    if kind == "two-step":
        async with s.sessions.begin() as db:
            await db.execute(update(Login).values(sign_in_url=f"{SITE}/two-step/login"))
    now = await turn_on(s)
    assert (now["automatic"], now["automatic_message"], now["state"]) == ("on", None, "ready")
    await s.check(2)
    await s.person.change(expire=True)
    await s.check()  # notices it and signs in
    watch = await s.check(2)
    assert (await s.state(), watch["problem"], watch["areas"][0]["text"]) == ("ready", None, "14 January")
    assert (await s.rows(Alert), await s.rows(Change)) == ([], [])
    assert await s.still_works()


async def test_a_wrong_password_at_the_first_try_keeps_nothing(setup):  # noqa: F811
    s = await setup()
    before = await attempts(s)
    now = await turn_on(s, "wrong")
    assert (now["automatic"], now["username"], now["state"]) == ("off", None, "ready")
    assert now["automatic_message"] == (
        "The site didn't let the app in. The password may be wrong, or the site asked for a code."
    )
    assert await attempts(s) == before + 1
    assert await s.still_works()  # the session from before
    async with s.sessions() as db:
        assert await db.scalar(text("SELECT count(*) FROM login WHERE password IS NOT NULL")) == 0


async def test_a_password_that_became_wrong_is_tried_once(setup):  # noqa: F811
    """Repeated attempts can lock an account."""
    s = await setup(watches=2)
    await turn_on(s)
    await s.check(2)
    async with s.sessions.begin() as db:
        login_row = await db.get(Login, s.login)
        login_row.password = login_row.username  # as if it had been changed at the site
    before = await attempts(s)
    await s.person.change(expire=True)
    await s.check()
    assert await s.take() is None
    assert await attempts(s) == before + 1
    (alert,) = await s.rows(Alert)
    assert alert.body == (
        "Signed you out, and signing in for you didn't work. 2 watches wait until you sign in again."
    )
    now = await login(s)
    assert (now["state"], now["automatic"]) == ("signed_out", "on")
    assert "The password may be wrong" in now["automatic_message"]
    # Once the user has signed in, it may try again.
    await s.signs_in()
    assert (await login(s))["automatic_message"] is None
    await s.check()
    await s.person.change(expire=True)
    before = await attempts(s)
    await s.check()
    assert await attempts(s) == before + 1


async def test_a_code_means_asking_the_user(setup):  # noqa: F811
    s = await setup()
    async with s.sessions.begin() as db:
        await db.execute(update(Login).values(sign_in_url=f"{SITE}/codes/login"))
    assert "asked for a code" in (await turn_on(s))["automatic_message"]


async def test_no_form_to_be_found(setup, site):  # noqa: F811
    await site.shows("<h1>We're closed</h1><input name=search>")
    s = await setup()
    async with s.sessions.begin() as db:
        await db.execute(update(Login).values(sign_in_url=site.url))
    now = await turn_on(s)
    assert now["automatic_message"] == "The app couldn't find where to type the username and password."


async def test_a_form_in_a_frame(setup, site):  # noqa: F811
    await site.shows('<h1>Welcome</h1><iframe src="/cookie/login" width=400 height=400></iframe>')
    s = await setup()
    async with s.sessions.begin() as db:
        await db.execute(update(Login).values(sign_in_url=site.url))
    assert (await turn_on(s))["automatic"] == "on"


async def test_the_password_is_not_typed_over_plain_http_elsewhere(setup):  # noqa: F811
    s = await setup()
    async with s.sessions.begin() as db:
        await db.execute(update(Login).values(sign_in_url=f"{SITE}/framed/login"))
    before = await attempts(s)
    now = await turn_on(s)  # the form in the frame comes from accounts.testsite
    assert now["automatic"] == "off"
    assert now["automatic_message"] == (
        "The sign-in form belongs to another site without a secure connection, so the password wasn't typed."
    )
    assert await attempts(s) == before


async def test_the_password_is_not_typed_at_another_address(setup, site):  # noqa: F811
    """The sign-in page now leads somewhere else, for example because someone took it over."""
    await site.shows("", status=302, headers={"location": "/cookie/login"})
    s = await setup()
    async with s.sessions.begin() as db:
        await db.execute(update(Login).values(sign_in_url=site.url))
    assert (await turn_on(s))["automatic"] == "on"
    async with s.sessions.begin() as db:
        # As if it had worked at another place the first time.
        await db.execute(update(Login).values(password_origin="https://testsite"))
    before = await attempts(s)
    await s.person.change(expire=True)
    await s.check()
    assert await attempts(s) == before
    now = await login(s)
    assert now["state"] == "signed_out"
    assert now["automatic_message"] == "The sign-in page is somewhere else now, so the password wasn't typed."


async def test_a_checker_stopped_while_signing_in_does_not_try_twice(setup):  # noqa: F811
    s = await setup()
    await turn_on(s)
    await s.check()
    await s.person.change(expire=True)
    before = await attempts(s)
    running = asyncio.create_task(s.checks.run(await s.take()))
    async with asyncio.timeout(60):
        while await attempts(s) == before:
            await asyncio.sleep(0.01)
    running.cancel()
    await asyncio.gather(running, return_exceptions=True)
    await s.person.change(expire=True)
    s.clock.advance(minutes=3)  # until nobody holds the job any more
    await s.check()
    assert await attempts(s) == before + 1
    assert (await login(s))["state"] == "signed_out"


async def test_a_site_that_is_down_is_not_a_try(setup, site):  # noqa: F811
    s = await setup()
    await turn_on(s)
    await s.check()
    await site.shows("", status=503)
    async with s.sessions.begin() as db:
        await db.execute(update(Login).values(sign_in_url=site.url))
    await s.person.change(expire=True)
    watch = await s.check()
    assert (watch["problem"]["code"], await s.state()) == ("site_error", "ready")
    async with s.sessions.begin() as db:
        await db.execute(update(Login).values(sign_in_url=s.person.sign_in_url))
    assert (await s.check(2))["problem"] is None


async def test_a_preview_signs_in_as_well(setup, preview):  # noqa: F811
    s = await setup()
    await turn_on(s)
    await s.person.change(expire=True)
    assert (await preview(s.person.url, s.login))["state"] == "ready"


async def test_the_password_reaches_no_log(setup, caplog):  # noqa: F811
    caplog.set_level("DEBUG")
    s = await setup()
    await turn_on(s)
    await turn_on(s, "hunter2-secret")
    assert PASSWORD not in caplog.text
    assert "hunter2" not in caplog.text
    assert s.person.name not in caplog.text


async def test_a_sign_in_page_that_is_gone_ends_with_asking_the_user(setup, site):  # noqa: F811
    """An outage passes, but an address that doesn't work any more never comes back by itself."""
    s = await setup()
    await turn_on(s)
    await s.check()
    await site.shows("", status=404)
    async with s.sessions.begin() as db:
        await db.execute(update(Login).values(sign_in_url=site.url))
    await s.person.change(expire=True)
    await s.check()
    assert (await s.state(), await s.rows(Alert)) == ("ready", [])
    s.clock.advance(hours=1)
    await s.check()
    assert await s.state() == "signed_out"
    assert len(await s.rows(Alert)) == 1
    assert (await login(s))["automatic_message"] == "The sign-in page couldn't be opened for an hour."


async def test_the_username_is_not_typed_elsewhere_either(setup, site):  # noqa: F811
    s = await setup()
    async with s.sessions.begin() as db:
        await db.execute(update(Login).values(sign_in_url=f"{SITE}/two-step/login"))
    assert (await turn_on(s))["automatic"] == "on"
    # The site was taken over, and leads to a form somewhere else that asks for the name first.
    elsewhere = "http://accounts.testsite:8000/two-step/login"
    await site.shows("", status=302, headers={"location": elsewhere})
    async with s.sessions.begin() as db:
        await db.execute(update(Login).values(sign_in_url=site.url))
    await s.person.change(expire=True)
    await s.check()
    assert (await login(s))[
        "automatic_message"
    ] == "The sign-in page is somewhere else now, so the password wasn't typed."


async def test_turning_it_on_after_the_key_has_changed(setup):  # noqa: F811
    s = await setup()
    async with s.sessions.begin() as db:
        await db.execute(update(Login).values(marks=b"\x01" + b"0" * 50))
    before = await attempts(s)
    assert (await turn_on(s))["automatic_message"] == "Sign in yourself first, and then turn this on."
    assert await attempts(s) == before
