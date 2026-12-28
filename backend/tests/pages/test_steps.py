"""Doing on a page what the user did there. Each test records on one version of a page, and repeats on another."""

import time

import pytest

from app.pages.elements import covered, find, tappable
from app.pages.loading import PageError
from app.pages.reading import Target, read
from app.pages.steps import (
    AlreadyDone,
    Hide,
    NoTap,
    Prepared,
    Scroll,
    at,
    finish,
    hide,
    is_risky,
    prepare,
    risky_words,
)
from app.pages.steps import tap as do_tap

ELSEWHERE = "http://accounts.testsite:8000"
FAR = "<p>line</p>" * 200


def popup(site, words="No thanks", name="taps", inside=None, id="pop"):
    inside = (
        inside or f"<button onclick=\"{site.tapped(name)};this.closest('.pop').remove()\">{words}</button>"
    )
    style = "position:fixed;inset:0;background:#0009;z-index:9;padding:200px"
    return f'<div class="pop" id="{id}" style="{style}"><h2>10% off</h2>{inside}</div>'


async def middle(page, words):
    """Where something is on the whole page, also in frames and components."""
    for frame in page.frames:
        element = frame.get_by_text(words, exact=True).last
        if await element.count():
            box = await element.bounding_box()
            top = await page.evaluate("scrollY")
            return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2 + top
    raise AssertionError(f"{words} isn't there")


@pytest.fixture
def record(opened, site):
    """What tapping on these words is written down as."""

    async def record(html, words="No thanks"):
        await site.shows(html)
        async with opened() as page:
            await page.wait_for_timeout(300)
            hit = await at(page, *await middle(page, words))
        assert not isinstance(hit, NoTap), hit
        return hit.step

    return record


@pytest.fixture
def replay(opened, site):
    """Does the steps on another version of the page, and gives back what was used and what can be read."""

    async def replay(html, *steps, prepared=None, quickly=False):
        await site.shows(html)
        prepared = prepared or Prepared()
        async with opened(quickly=quickly) as page:
            await prepare(page, steps, prepared)
            await finish(page, steps, prepared)
            snapshot = await read(page, [None], picture=False, wait=False, hide=hide(steps))
            await page.wait_for_timeout(200)  # for what's counted
        return prepared, snapshot.readings[0].text

    return replay


@pytest.fixture
async def kinds(site):
    """The same popup in all the ways in which sites build them."""
    button = f'<button style="font-size:30px" onclick="{site.tapped()};done()">No thanks</button>'
    gone = "onmessage = () => document.querySelector('.pop').remove()"
    framed = f'<body style="margin:0"><script>const done = () => parent.postMessage(1, "*")</script>{button}'
    component = f"""<x-pop class="pop"></x-pop><script>const done = () => document.querySelector('.pop').remove();
      const root = document.querySelector('x-pop').attachShadow({{mode: 'open'}});
      root.innerHTML = `<div><section style="position:fixed;inset:0;background:#999">{button}</section></div>`</script>"""
    in_frame = f"""<body style="margin:0"><x-in></x-in><script>const done = () => parent.postMessage(1, "*");
      document.querySelector('x-in').attachShadow({{mode: 'open'}}).innerHTML = `<p>{button}</p>`</script>"""
    await site.shows(framed, name=f"{site.name}-framed")
    await site.shows(in_frame, name=f"{site.name}-both")
    style = "position:fixed;top:100px;left:100px;width:500px;height:300px"

    def frame(host, name):
        address = f"{host}/page/{site.name}-{name}"
        return f'<iframe class="pop" src="{address}" style="{style}"></iframe><script>{gone}</script>'

    return {
        "plain": popup(site),
        "component": component,
        "frame": frame("", "framed"),
        "frame from another site": frame(ELSEWHERE, "framed"),
        "component in a frame": frame("", "both"),
    }


@pytest.mark.parametrize(
    "kind", ["plain", "component", "frame", "frame from another site", "component in a frame"]
)
async def test_a_popup_is_closed_again(record, replay, site, kinds, kind):
    html = f"<main><p>Order</p>{FAR}</main>{kinds[kind]}"
    step = await record(html)
    assert (step.tag, step.words) == ("button", "No thanks")
    prepared, text = await replay(html, step)
    assert prepared.used == {0}
    assert await site.count() == 1
    assert "No thanks" not in text


@pytest.mark.parametrize(
    ("then", "taps"),
    [
        ("{0}", 1),
        ("<div>Sale</div><div>{0}</div>", 1),  # somewhere else, and in something else
        ("ACCEPT  all (3)", 1),
        ("another at its place", 0),
        ("two", 0),
        ("", 0),
        ("covered", 0),
    ],
)
async def test_only_the_right_one_is_tapped(record, replay, site, then, taps):
    before = popup(site, "Accept all (12)")
    step = (await record(before, "Accept all (12)")).model_copy(update={"needed": False})
    other = popup(site, "Order now")
    texts = {
        "ACCEPT  all (3)": popup(site, "ACCEPT  all (3)"),
        "another at its place": other,
        "two": before + popup(site, "Accept all", id="two"),
        "covered": before + '<div style="position:fixed;inset:0;z-index:99;background:#fff">Wait</div>',
    }
    prepared, _ = await replay("<p>x</p>" + texts.get(then, then.format(before)), step)
    assert (await site.count(), prepared.used) == (taps, {0} if taps else set())


async def test_an_icon_is_known_by_its_description_or_its_place(record, replay, site, opened):
    def page(label, more=""):
        icon = f'<button {label} onclick="{site.tapped()}"><svg width="40" height="40"></svg></button>'
        return f"<main>{more}{icon}</main>"

    steps = []
    for label in ('aria-label="Close"', ""):
        await site.shows(page(label))
        async with opened() as window:
            box = await window.locator("button").bounding_box()
            steps.append((await at(window, box["x"] + 20, box["y"] + 20)).step)
    assert [(step.words, step.label) for step in steps] == [("", "Close"), ("", "")]
    steps = [step.model_copy(update={"needed": False}) for step in steps]
    before = "<button>New</button>"
    for step, label, taps in ((steps[0], 'aria-label="Close"', 1), (steps[1], "", 0)):
        count = await site.count()
        await replay(page(label, before), step)
        assert await site.count() - count == taps  # moved, and only one says what it is


async def test_a_popup_that_comes_late_and_covers_the_next_step(record, replay, site):
    late = popup(site, name="closed").replace("'", "\\'").replace("\n", "")
    script = (
        f"<script>setTimeout(() => document.body.insertAdjacentHTML('beforeend', '{late}'), 5500)</script>"
    )
    more = f"<button onclick=\"{site.tapped()};this.outerHTML='<p>all of it</p>'\">Show more</button>"
    close = (await record(popup(site, name="closed"))).model_copy(update={"needed": False})
    show = await record(more, "Show more")
    slow = "<script>setTimeout(() => document.querySelector('#m').hidden = false, 6000)</script>"
    _, text = await replay(f'<div id="m" hidden>{more}</div>{script}{slow}', close, show)
    assert (await site.count("closed"), await site.count()) == (1, 1)
    assert "all of it" in text and "10% off" not in text


async def test_what_is_not_there_costs_5_seconds_at_most(record, opened, site):
    steps = [await record(popup(site, words), words) for words in ("One", "Two", "Three")]
    await site.shows("<p>x</p>")
    prepared = Prepared()
    async with opened() as page:
        await page.wait_for_load_state("load")
        start = time.monotonic()
        await prepare(page, [step.model_copy(update={"needed": False}) for step in steps], prepared)
        assert 4 < time.monotonic() - start < 8
    assert prepared.used == set()


async def test_a_needed_step_that_fails_names_its_words(record, replay, site):
    step = await record("<button>Show more</button>", "Show more")
    with pytest.raises(PageError) as error:
        await replay("<p>x</p>", step.model_copy(update={"needed": True}))
    assert (error.value.code, error.value.detail) == ("step_failed", "Show more")


ENTRIES = "addEventListener('scroll', () => { if (n < %d) { n++; box.insertAdjacentHTML('beforeend', `<p style='height:900px'>part ${n}</p>`) } }, true)"


@pytest.mark.parametrize("inner", [False, True])
async def test_scrolling(replay, inner):
    style = "height:100vh;overflow:auto" if inner else ""
    page = '<body style="margin:0"><div id="box" style="{}"><p style="height:1500px">start</p></div><script>let n = 0; {}</script>'
    _, text = await replay(page.format(style, ENTRIES % 3), Scroll(do="scroll"))
    assert text.split("\n") == ["start", "part 1", "part 2", "part 3"]


async def test_an_endless_page_is_scrolled_for_15_seconds(replay):
    page = (
        f'<div id="box"><p style="height:1500px">start</p></div><script>let n = 0; {ENTRIES % 9999}</script>'
    )
    start = time.monotonic()
    _, text = await replay(page, Scroll(do="scroll"))
    assert 14 < time.monotonic() - start < 25
    assert text.count("part") > 10


AD = '<div class="ad-slot big" id="{}">Buy {} now</div>'
ADVERT = Hide(
    do="hide", selector="main > div:nth-of-type(1)", tag="div", id="", classes=["ad-slot", "big"], words="Buy"
)


@pytest.mark.parametrize("quickly", [False, True])
async def test_hidden_parts(replay, quickly):
    page = f"<main><p>Price</p>{AD.format('a', 'shoes')}<p>Stock</p></main>"
    _, text = await replay(page, ADVERT, quickly=quickly)
    assert text == "Price\nStock"
    other = page.replace("ad-slot big", "ad-slot wide").replace("shoes", "hats")
    assert (await replay(other, ADVERT, quickly=quickly))[1] == "Price\nStock"
    moved = f"<div>x</div><main><div>Notice</div>{AD.format('b', 'hats')}</main>"
    assert (await replay(moved, ADVERT, quickly=quickly))[1] == "x\nNotice"
    prepared, text = await replay("<main><div class='box'>Notice</div></main>", ADVERT, quickly=quickly)
    assert (prepared.used, text) == (set(), "Notice")


async def test_hiding_on_a_page_with_strict_rules_and_a_late_advert(opened, site):
    await site.shows(
        f"<main><p id=p>Price</p>{AD.format('a', 'shoes')}</main>",
        headers={"content-security-policy": "default-src 'none'"},
    )
    async with opened() as page:
        for expected in ("Price", "Price"):
            snapshot = await read(page, [None], picture=False, wait=False, hide=[ADVERT])
            assert snapshot.readings[0].text == expected
            late = "document.querySelector('main > div').outerHTML = '<div class=\"ad-slot big\">Late</div>'"
            await page.evaluate(late)


async def test_what_is_watched_is_never_hidden(opened, site):
    await site.shows(f"<main>{AD.format('a', '<b id=price>5</b> shoes')}</main>")
    async with opened() as page:
        for selector, expected in (("#price", "5"), ("#a", "Buy 5 shoes now"), ("main", "")):
            await page.reload()
            snapshot = await read(page, [Target(selector)], picture=False, wait=False, hide=[ADVERT])
            assert snapshot.readings[0].text == expected


async def test_places_far_down_and_behind_a_fixed_header(record, replay, site, opened):
    fixed = "position:fixed;left:0;width:100%;height:100px;background:#fff"
    bars = f'<div style="{fixed};top:0">Menu</div><div style="{fixed};bottom:0">Cookies</div>'
    button = f'<button onclick="{site.tapped()}">Load the rest</button>'
    html = f"{bars}{FAR}{button}{FAR}"
    step = await record(html, "Load the rest")
    assert step.words == "Load the rest"
    await replay(html, step)
    assert await site.count() == 1
    await site.shows(html)
    async with opened() as page:
        assert (await at(page, 30, 20)).step.words == "Menu"  # at the top, the bar is what's there


@pytest.mark.parametrize(
    ("html", "reason"),
    [
        ("<input style='width:300px;height:50px'>", "typing"),
        ("<textarea style='width:300px;height:50px'></textarea>", "typing"),
        ("<select style='width:300px;height:50px'><option>a</select>", "typing"),
        ("<div contenteditable style='width:300px;height:50px'>a</div>", "typing"),
        (
            "<x-y style='display:block;width:300px;height:50px'></x-y><script>document.querySelector('x-y').attachShadow({mode: 'closed'}).innerHTML = '<button style=\"width:300px;height:50px\">x</button>'</script>",
            "unreachable",
        ),
        ("", "nothing"),
    ],
)
async def test_what_can_not_be_tapped(opened, site, html, reason):
    await site.shows(f'<body style="margin:0">{html}')
    async with opened() as page:
        assert await at(page, 30, 25) == NoTap(reason)


async def test_a_checkbox_can_be_tapped(record, replay):
    box = "<label><input type=checkbox onclick='out.textContent = this.checked'> Only in stock</label><p id=out></p>"
    step = await record(box, "Only in stock")
    assert (await replay(box, step))[1].endswith("true")


async def test_the_dark_part_around_a_popup(opened, site, replay):
    """Many popups close when one taps next to them. Its middle is the popup itself."""
    html = f"""<div id="b" onclick="if (event.target === this) {{ {site.tapped()}; this.remove() }}"
      style="position:fixed;inset:0;background:#0009"><p style="margin:300px;height:200px;background:#fff">Hi</p></div>"""
    await site.shows(html)
    async with opened() as page:
        step = (await at(page, 40, 60)).step
    await replay(html, step)
    assert await site.count() == 1


@pytest.mark.parametrize(
    ("words", "risky"),
    [
        ("Order now", True),
        ("Buy", True),
        ("Place your order", True),
        ("Delete account", True),
        ("Cancel subscription", True),
        ("Jetzt bestellen", True),
        ("Löschen", True),
        ("Commander", True),
        ("S'abonner", True),
        ("Pagar ahora", True),
        ("اشترِ الآن", True),
        ("إرسال", True),
        ("Cancel", False),
        ("Border", False),
        ("Sort order", False),
        ("Your orders", False),
        ("Accept all", False),
        ("No thanks", False),
        ("Show more", False),
        ("Continue without subscribing", False),
        ("Add to cart", True),
        ("Add to basket", True),
        ("In den Warenkorb", True),
        ("Ajouter au panier", True),
        ("Añadir al carrito", True),
        ("أضف إلى السلة", True),
        ("Unsubscribe", True),
        ("Sign out", True),
        ("Log out", True),
        ("Abmelden", True),
        ("Place bid", True),
        ("Vote", True),
        ("Add to list", False),
        ("Confirm my choices", False),
        ("", False),
    ],
)
def test_risky_words(words, risky):
    assert risky_words(words) is risky


async def test_forms(opened, site):
    html = """<form method="{}" action="/count/x"><button {}>{}</button></form>"""
    for method, kind, words, risky in (
        ("post", "", "Go on", True),
        ("get", "", "Search", False),
        ("post", "type=button", "More", False),
        ("post", "", "Accept all cookies", False),
        ("post", "", "Alle akzeptieren", False),
    ):
        await site.shows(html.format(method, kind, words))
        async with opened() as page:
            assert is_risky(await at(page, *await middle(page, words))) is risky, words


async def test_careful_taps_are_not_repeated(record, replay, site):
    html = popup(site, "Order now")
    step = (await record(html, "Order now")).model_copy(update={"careful": True, "needed": True})
    prepared, _ = await replay(html, step)
    assert prepared.done == {0}
    with pytest.raises(AlreadyDone):
        await replay(html, step, prepared=prepared)
    assert await site.count() == 1


async def test_a_page_without_scripts(record, replay, site):
    html = f"<main>{popup(site)}{AD.format('a', 'shoes')}</main>"
    step = await record(html)
    prepared, text = await replay(
        html, step.model_copy(update={"needed": False}), Scroll(do="scroll"), ADVERT, quickly=True
    )
    assert "No thanks" in text and "shoes" not in text
    assert prepared.used == {2}
    with pytest.raises(PageError):
        await replay(html, step.model_copy(update={"needed": True}), quickly=True)


async def test_a_new_window_is_closed_and_questions_are_answered_with_no(record, replay, site, opened):
    html = (
        """<button onclick="window.open('/count/w'); document.title = confirm('Sure?')">Go</button><p>x</p>"""
    )
    step = await record(html, "Go")
    async with opened() as page:
        await prepare(page, [step], Prepared())
        assert (await page.title(), len(page.context.pages)) == ("false", 1)


# What lies in front


BARS = {
    "nothing": ("", False),
    "popup": ('<div style="position:fixed;inset:0;background:#0009;z-index:9">10% off</div>', True),
    "cookies": (
        '<div style="position:fixed;bottom:0;height:120px;width:100%;background:#222">Cookies</div>',
        False,
    ),
    "header": ('<div style="position:fixed;top:0;height:70px;width:100%;background:#222">Home</div>', False),
    "dialog": (
        "<dialog style='width:900px;height:600px'>Hi</dialog><script>document.querySelector('dialog').showModal()</script>",
        True,
    ),
}


@pytest.mark.parametrize("name", BARS)
async def test_what_covers_the_page(opened, site, name):
    html, expected = BARS[name]
    await site.shows(f'<body style="margin:0">{FAR}{html}')
    async with opened() as page:
        assert await covered(page) is expected


async def test_a_page_that_is_one_fixed_box(opened, site):
    await site.shows(f"<div style='position:fixed;inset:0;overflow:auto'>{FAR}</div>")
    async with opened() as page:
        assert await covered(page) is False
        assert not any(element.front for element in (await find(page)).elements)


async def test_elements_know_whether_they_are_in_front(opened, site):
    await site.shows(f"<main><p>Behind</p>{FAR}</main>{popup(site)}")
    async with opened() as page:
        front = {e.text: e.front for e in (await find(page)).elements}
    assert (front["Behind"], front["No thanks"], front["10% off"]) == (False, True, True)


async def test_frames_and_components_can_be_chosen(opened, site):
    await site.shows("""<main><p>x</p><iframe title="Advert" srcdoc="Buy" width="300" height="200"></iframe>
      <iframe srcdoc="" width="1" height="1"></iframe><x-ad style="display:block;height:90px" aria-label="Offer"></x-ad>
      <script>document.querySelector('x-ad').attachShadow({mode: 'open'}).innerHTML = '<p>Buy more</p>'</script></main>""")
    async with opened() as page:
        found = [(e.tag, e.kind, e.label) for e in (await find(page)).elements if e.kind != "text"]
    assert found == [("iframe", "frame", "Advert"), ("x-ad", "frame", "Offer")]


async def test_what_can_be_tapped(opened, site, kinds):
    html = (
        f'<a href="#x">Home</a><p>text</p><button hidden>no</button>{FAR}<button aria-label="Close"></button>'
    )
    await site.shows(html + kinds["frame"] + popup(site, "Later"))
    async with opened() as page:
        await page.wait_for_timeout(300)
        things = await tappable(page)
        assert [thing.words for thing in things] == ["Later", "Close"]  # the others lie behind the popup
        assert (await at(page, things[0].x, things[0].y)).step.words == "Later"
        assert (await at(page, things[1].x, things[1].y)).step.label == "Close"
        await do_tap(page, (await at(page, things[0].x, things[0].y)).step, wait=0)
        things = await tappable(page)
        assert [thing.words for thing in things] == ["No thanks", "Home", "Close"]
        assert (await at(page, things[0].x, things[0].y)).step.words == "No thanks"


async def test_a_tap_that_can_not_be_found_again_is_not_a_step(opened, site):
    await site.shows(popup(site))
    async with opened() as page:
        hit = await at(page, *await middle(page, "No thanks"))
        assert await do_tap(page, hit.step, wait=5)
        assert not await do_tap(page, hit.step, wait=0)


@pytest.mark.parametrize("how", ["link", "script"])
@pytest.mark.parametrize("delay", [1, 4])
async def test_a_tap_that_leads_to_a_slow_page(record, opened, site, how, delay):
    """The browser waits for the page that a tap leads to. That doesn't mean that nothing was tapped."""
    slow = f"{site.name}-slow"
    await site.shows("<p>All of them</p>", name=slow, delay=delay)
    to = (
        f'href="/page/{slow}"' if how == "link" else f"""href="#" onclick="location.href = '/page/{slow}'" """
    )
    html = f"""<a {to} onmousedown="{site.tapped()}">Show all</a>"""
    step = await record(html, "Show all")
    await site.shows(html)
    prepared = Prepared()
    async with opened() as page:
        start = time.monotonic()
        await prepare(page, [step.model_copy(update={"needed": True, "careful": True})], prepared)
        assert time.monotonic() - start < delay + 8
        assert page.url.endswith(slow)
        assert (await read(page, [None], picture=False, wait=False)).readings[0].text == "All of them"
    assert (await site.count(), prepared.used) == (1, {0})


async def test_what_is_watched_is_shown_again_if_it_was_hidden(opened, site):
    await site.shows(f"<main>{AD.format('a', '<b id=price>5</b> shoes')}</main>")
    async with opened() as page:
        for keep, expected in (([], ""), (["#price"], "5")):
            await prepare(page, [ADVERT], Prepared(), keep)
            snapshot = await read(page, [Target("#price")], picture=False, wait=False, hide=[ADVERT])
            assert snapshot.readings[0].text == "5"
            await finish(page, [ADVERT], Prepared(), keep)
            text = await page.evaluate("document.querySelector('main').innerText.trim()")
            assert ("5" in text) is (expected == "5")


async def test_a_popup_far_down_that_is_not_fixed(record, replay, site):
    style = "position:absolute;top:1500px;left:100px;width:500px;height:300px;z-index:500;background:#fff"
    button = f'<button onclick="{site.tapped()};this.parentElement.remove()">Close it</button>'
    html = f'{FAR}<div style="{style}">{button}</div>'
    step = await record(html, "Close it")
    assert step.words == "Close it"
    await replay(html, step)
    assert await site.count() == 1


async def test_a_tap_that_starts_a_download(record, opened, site):
    await site.shows("a,b", name=f"{site.name}-file", headers={"content-disposition": "attachment"})
    html = f'<p>x</p><a href="/page/{site.name}-file">Get it</a>'
    step = await record(html, "Get it")
    await site.shows(html)
    async with opened() as page:
        start = time.monotonic()
        await prepare(page, [step], Prepared())
        assert time.monotonic() - start < 10
        assert page.url == site.url
