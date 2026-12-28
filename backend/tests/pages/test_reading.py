import time
from dataclasses import replace
from io import BytesIO

import pytest
from PIL import Image

from app.pages.elements import pickable
from app.pages.reading import Reading, Target, normal, read

PRICE = '<div id="a"><div>Price</div><div>10&nbsp;EUR</div></div>'


def texts(snapshot):
    return [r.text for r in snapshot.readings]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("  a \t b\u00a0c  ", "a b c"),
        ("a\r\n\n \n b", "a\nb"),
        ("cafe\u0301", "caf\u00e9"),
        ("\u200bزر\u200f الطلب\n", "زر الطلب"),
        ("", ""),
        ("a\x00b\ud83dc \U0001f600", "abc \U0001f600"),  # can't be saved, except for the last one
    ],
)
def test_normal(raw, expected):
    assert normal(raw) == expected


async def test_reads_text_as_people_see_it(load):
    snapshot = await load(f"<title>Shop</title>{PRICE}<p hidden>no</p><script>1</script>", "#a", None)
    assert texts(snapshot) == ["Price\n10 EUR", "Price\n10 EUR"]
    assert snapshot.title == "Shop"
    assert not snapshot.shortened


async def test_missing_empty_and_hidden(load):
    html = '<b id="empty"> </b><b id="hidden" style="display:none">secret</b>'
    snapshot = await load(html, "#missing", "#empty", "#hidden")
    assert texts(snapshot) == [None, "", ""]
    assert snapshot.readings[0] == Reading(None, None, seen=False)


async def test_the_first_visible_match_counts(load):
    html = '<i class="p" style="display:none">old</i><i class="p">new</i><i class="p">newer</i>'
    assert texts(await load(html, ".p", "//i[3]", "(//i)[2]")) == ["new", "newer", "new"]


async def test_a_selector_that_makes_no_sense_finds_nothing(load):
    assert texts(await load(PRICE, "#a[[", "//div[")) == [None, None]


async def test_reads_what_is_in_a_field(load):
    assert texts(await load('<input id="a" value="14 January">', "#a")) == ["14 January"]


async def test_waits_for_the_finished_text(load, site):
    await site.shows("14 January", name=f"{site.name}-data", delay=2)
    html = f"""<p id="a">Loading…</p><script>
      fetch('/page/{site.name}-data').then(r => r.text()).then(t => document.getElementById('a').textContent = t)
    </script>"""
    assert texts(await load(html, "#a")) == ["14 January"]


async def test_does_not_wait_long_for_what_is_not_there(load):
    start = time.monotonic()
    assert texts(await load(PRICE, "#a", "#on-hold")) == ["Price\n10 EUR", None]
    assert time.monotonic() - start < 9


async def test_a_clock_on_the_page_does_not_block_reading(load):
    html = """<p id="a">0</p><script>
      setInterval(() => document.getElementById('a').textContent = performance.now(), 100)</script>"""
    start = time.monotonic()
    (text,) = texts(await load(html, "#a"))
    assert float(text) > 0
    assert time.monotonic() - start < 25


async def test_quickly_and_fully_read_the_same(load):
    html = f"""<h1>Orders</h1>{PRICE}<ul><li>One<li>Two</ul><table><tr><td>a<td>b<tr><td>c<td>d</table>
      <p>Line<br>break</p><p style="display:none">no</p>"""
    selectors = ["h1", "#a", "ul", "table", "p", None]
    assert texts(await load(html, *selectors)) == texts(await load(html, *selectors, quickly=True))


async def test_quickly_runs_no_scripts_and_loads_nothing_else(load, site):
    for part in ("img", "css", "js"):
        await site.shows("", name=f"{site.name}-{part}")
    html = f"""<link rel="stylesheet" href="/page/{site.name}-css"><img src="/page/{site.name}-img">
      <script src="/page/{site.name}-js"></script><p id="a">before</p>
      <script>document.getElementById('a').textContent = 'after'</script>"""
    assert texts(await load(html, "#a", quickly=True)) == ["before"]
    assert [await site.visits(f"{site.name}-{part}") for part in ("img", "css", "js")] == [0, 0, 0]
    assert texts(await load(html, "#a")) == ["after"]
    assert [await site.visits(f"{site.name}-{part}") for part in ("img", "css", "js")] == [1, 1, 1]


# Pictures


def size(snapshot):
    return Image.open(BytesIO(snapshot.picture)).size


async def test_the_picture_shows_the_areas_and_what_is_around_them(load):
    html = """<body style="margin:0"><div style="height:1000px"></div><p id="a" style="margin:0;height:50px">x</p>
      <div style="height:300px"></div><p id="b" style="margin:0;height:50px">y</p><div style="height:3000px">"""
    snapshot = await load(html, "#a", "#b", picture=True)
    assert snapshot.picture_top == 800
    assert size(snapshot) == (1280, 800)  # from 200 above the first to 200 below the last
    assert snapshot.readings[0].box == (0, 1000, 1280, 50)


async def test_the_picture_of_a_whole_page(load):
    snapshot = await load('<body style="margin:0"><div style="height:900px">x</div>', None, picture=True)
    assert (snapshot.picture_top, size(snapshot)) == (0, (1280, 900))


async def test_a_page_that_is_longer_than_its_body(load):
    # Some sites give the body the height of the window, and let everything flow out of it.
    html = """<style>html, body { height: 100%; margin: 0 }</style><div style="height:3000px">x</div>"""
    snapshot = await load(html, None, picture=True)
    assert snapshot.readings[0].box == (0, 0, 1280, 3000)
    assert size(snapshot) == (1280, 3000)


async def test_a_long_page_with_images_that_load_when_seen(load, site):
    # Pictures of such a page used to hang: a long table with a flag in every row.
    svg = (
        "<svg xmlns='http://www.w3.org/2000/svg' width='20' height='20'><rect width='20' height='20'/></svg>"
    )
    await site.shows(svg, name=f"{site.name}-flag", headers={"content-type": "image/svg+xml"}, delay=0.2)
    rows = "".join(
        f"<tr><td><img loading='lazy' width='23' height='15' src='/page/{site.name}-flag?{n}'><td>Country {n}"
        f"<td>{n * 1000}<td>{'text ' * 20}</tr>"
        for n in range(1000)
    )
    start = time.monotonic()
    snapshot = await load(f"<h1>Countries</h1><table id='t'>{rows}</table>", None, picture=True)
    assert time.monotonic() - start < 25
    assert size(snapshot) == (1280, 4000)


async def test_outlines_fit_when_the_page_depends_on_the_window(load):
    # The first part is as tall as the window, and the window is made taller for the picture.
    html = """<body style="margin:0"><div style="height:50vh">hero</div>
      <p id="a" style="margin:0;height:50px;background:#f00">x</p><div style="height:900px"></div>
      <p id="b" style="margin:0;height:50px;background:#00f">y</p><div style="height:900px"></div>"""
    snapshot = await load(html, "#a", "#b", picture=True)
    image = Image.open(BytesIO(snapshot.picture)).convert("RGB")
    for reading, colour in zip(snapshot.readings, [(255, 0, 0), (0, 0, 255)], strict=True):
        x, y, width, height = reading.box
        found = image.getpixel((x + width // 2, y - snapshot.picture_top + height // 2))
        assert all(abs(a - b) < 40 for a, b in zip(found, colour, strict=True)), (reading, found)


async def test_enormous_pages_finish(load):
    line = "<p style='margin:0;height:50px'>" + "word " * 200 + "</p>"  # 1,000 characters
    start = time.monotonic()
    snapshot = await load(
        f'<body style="margin:0">{line * 1000}<p id="end">end</p>', None, "#end", picture=True
    )
    assert time.monotonic() - start < 45
    assert snapshot.shortened
    assert len(snapshot.readings[0].text) == 200_000
    assert snapshot.readings[1].text == "end"
    assert size(snapshot) == (1280, 4000)


# More than text


def looking(*selectors):
    return [Target(selector, look=True) for selector in selectors]


async def test_a_banner_with_changing_pictures_holds_up_nobody_else(load):
    html = """<div id="a">x<p id="b" style="height:50px"></p></div><script>let n = 0;
      setInterval(() => document.getElementById('b').style.background = `url(/picture/${n++})`, 100)</script>"""
    start = time.monotonic()
    await load(html, "#a")
    assert time.monotonic() - start < 14


SHOE = '<img src="/picture/shoe?sig=1" width="100" height="100">'


@pytest.mark.parametrize(
    ("html", "seen"),
    [
        ("Order now", True),
        (SHOE, True),
        ('<svg width="30" height="30"><circle r="9"/></svg>', True),
        ("<iframe srcdoc='x'></iframe>", True),
        ("<input>", True),
        ('<div style="width:50px;height:50px;background:url(/picture/hat)"></div>', True),
        ("", False),
        ("<span></span>", False),
        (f'<div style="display:none">x{SHOE}</div>', False),
        (f'<div style="opacity:0">x{SHOE}</div>', False),
        ('<img src="/picture/dot?size=1">', False),  # counts visitors
        ('<iframe srcdoc="" style="width:0;height:0;border:0"></iframe>', False),
    ],
)
async def test_whether_there_is_something_to_see(load, html, seen):
    snapshot = await load(f'<div id="a">{html}</div><div id="b">b</div>', *looking("#a", "#b", "#c"))
    assert [r.seen for r in snapshot.readings] == [seen, True, False]


async def test_pictures_are_known_by_their_path(load):
    html = """<div id="a"><img src="/picture/shoe?sig=1"><img src="/picture/shoe?sig=2"><img src="/picture/hat">
      <img src="/picture/icon?size=10"><p style="height:50px;background:url('/picture/wall?x')"></p>
      <img src="/picture/hidden" hidden></div><p id="b">x</p>"""
    snapshot = await load(html, *looking("#a", "#b"))
    assert snapshot.readings[0].pictures == ("/picture/shoe", "/picture/hat", "/picture/wall")
    assert snapshot.readings[1].pictures == ()


async def test_pictures_without_an_address_of_their_own(load):
    one, two = (
        f"data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' id='{'x' * n}'/>" for n in (150, 151)
    )
    html = f'<div id="a"><img src="{one}" width=50 height=50><img src="{two}" width=50 height=50></div>'
    names = (await load(html, *looking("#a"))).readings[0].pictures
    assert len(set(names)) == 2
    assert all(len(name) < 40 for name in names)
    assert (await load(html, *looking("#a"))).readings[0].pictures == names


BEFORE = "<main><p>a</p><button>Order</button><p>b</p></main>"


@pytest.mark.parametrize(
    ("then", "text", "unsure"),
    [
        (BEFORE, "Order", False),
        ("<main><p>a</p><p>b</p></main>", None, False),  # gone
        ("<main><p>a</p><button>New</button><button>Order</button><p>b</p></main>", None, True),  # moved
        ("<section><p>something else</p></section>", None, True),  # everything was rebuilt
        ("<main><p>a</p><button>New</button><p>b</p></main>", "New", False),  # another one instead
        (
            "<main><p>a</p><button hidden>Order</button><p>b</p></main>",
            "",
            False,
        ),  # there, but not to be seen
        (BEFORE + BEFORE.replace("main", "div"), "Order", False),
    ],
)
async def test_gone_or_moved(opened, site, then, text, unsure):
    await site.shows(BEFORE)
    async with opened() as page:
        selector = next(e.selector for e in await pickable(page) if e.text == "Order")
        target = Target(selector, exact=True, look=True, track=True)
        lost = (await read(page, [target], picture=False, wait=False)).readings[0].lost
    assert (lost.tag, lost.text, lost.around) == ("button", "Order", ("main",))
    await site.shows(then)
    async with opened() as page:
        (reading,) = (await read(page, [replace(target, lost=lost)], picture=False, wait=False)).readings
    assert (reading.text, reading.unsure, reading.seen) == (text, unsure, bool(text))


async def test_a_picture_that_moved(opened, site):
    shows = "<main><p>a</p>{}<p>b</p></main>"
    await site.shows(shows.format(SHOE))
    async with opened() as page:
        selector = next(e.selector for e in await pickable(page) if e.kind == "picture")
        target = Target(selector, exact=True, look=True, track=True)
        lost = (await read(page, [target], picture=False, wait=False)).readings[0].lost
    for more, unsure in ((SHOE + SHOE.replace("shoe", "hat"), True), ("", False)):
        await site.shows(shows.format(more))
        async with opened() as page:
            (reading,) = (await read(page, [replace(target, lost=lost)], picture=False, wait=False)).readings
        assert (reading.text, reading.unsure) == (None, unsure)


async def test_what_was_never_seen_can_not_be_called_gone(opened, site):
    await site.shows(BEFORE)
    async with opened() as page:
        targets = [Target("#x", exact=True, look=True, track=True), Target("#x", look=True, track=True)]
        exact, typed = (await read(page, targets, picture=False, wait=False)).readings
    assert (exact.unsure, typed.unsure) == (True, False)


def orders(*rows):
    return (
        "<main><h1>Orders</h1><ul>" + "".join(f"<li>{row} <b>open</b></li>" for row in rows) + "</ul></main>"
    )


BIKE, LAMP, SOFA = "Order 1 bike EUR 90", "Order 2 lamp EUR 5", "Order 3 sofa EUR 400"


@pytest.mark.parametrize(
    ("then", "text"),
    [
        ((BIKE, LAMP, SOFA), LAMP),
        ((BIKE, SOFA), "gone"),  # the next one has taken its place
        ((BIKE,), "gone"),
        ((LAMP, SOFA), LAMP),  # it has moved up
        (("Newer chair EUR 60", BIKE, LAMP, SOFA), LAMP),
        ((BIKE, "Order 2 lamp EUR 4", SOFA), "Order 2 lamp EUR 4"),
        (("Newer chair EUR 60", BIKE, "Order 2 lamp EUR 4", SOFA), "unsure"),  # moved, and not quite the same
        (("Newer chair EUR 60", BIKE, SOFA), "gone"),
        ((BIKE, "Something else entirely", SOFA), "unsure"),
        (("x", "y", "z"), "unsure"),
        # All of them have changed a little, as in a list with prices or stock.
        (("Order 1 bike EUR 80", "Order 2 lamp EUR 4", "Order 3 sofa EUR 300"), "Order 2 lamp EUR 4"),
        (("Order 9 desk EUR 7", "Order 1 bike EUR 80", "Order 2 lamp EUR 4"), "unsure"),
    ],
)
@pytest.mark.parametrize("part", ["li", "b"])
async def test_an_entry_of_a_list_is_followed(opened, site, then, text, part):
    """Its place says nothing: when one is gone, the next one is there."""
    await site.shows(orders(BIKE, LAMP, SOFA))
    async with opened() as page:
        found = [e for e in await pickable(page) if e.tag == part]
        target = Target(found[1].selector, exact=True, look=True, track=True)
        first = (await read(page, [target], picture=False, wait=False)).readings[0]
    assert first.lost.item["text"] == f"{LAMP} open"
    await site.shows(orders(*then))
    async with opened() as page:
        (reading,) = (
            await read(page, [replace(target, lost=first.lost)], picture=False, wait=False)
        ).readings
    if text in ("gone", "unsure"):
        assert (reading.text, reading.unsure) == (None, text == "unsure")
    else:
        assert reading.text == ("open" if part == "b" else f"{text} open")
        assert reading.lost.item["text"] == f"{text} open"


async def test_the_only_entry_of_a_list_can_change_completely(opened, site):
    await site.shows("<ul><li>On hold</li></ul>")
    async with opened() as page:
        target = Target("ul > li:nth-of-type(1)", exact=True, track=True)
        lost = (await read(page, [target], picture=False, wait=False)).readings[0].lost
    await site.shows("<ul><li>Delivered</li></ul>")
    async with opened() as page:
        (reading,) = (await read(page, [replace(target, lost=lost)], picture=False, wait=False)).readings
    assert reading.text == "Delivered"


ICON = '<button aria-label="{}"><svg width="30" height="30"><circle r="9"/></svg></button>'


@pytest.mark.parametrize(
    ("then", "unsure"),
    [
        (ICON.format("Share") + ICON.format("Order"), True),  # moved
        (ICON.format("Share") * 2, False),
        ("", False),
    ],
)
async def test_an_icon_is_known_by_its_description(opened, site, then, unsure):
    await site.shows(f"<main><p>a</p>{ICON.format('Order')}<p>b</p></main>")
    async with opened() as page:
        (icon,) = [e for e in await pickable(page) if e.tag == "button"]
        assert (icon.kind, icon.label) == ("picture", "Order")
        target = Target(icon.selector, exact=True, look=True, track=True)
        lost = (await read(page, [target], picture=False, wait=False)).readings[0].lost
    await site.shows(f"<main><p>a</p>{then}<p>b</p></main>")
    async with opened() as page:
        (reading,) = (await read(page, [replace(target, lost=lost)], picture=False, wait=False)).readings
    assert (reading.text, reading.unsure) == (None, unsure)


async def test_an_icon_that_says_nothing_about_itself(opened, site):
    nameless = ICON.replace(' aria-label="{}"', "")
    lost = None
    for html, expected in ((nameless, False), (nameless * 2, True), ("", False)):
        await site.shows(f"<main><p>a</p>{html}</main>")
        target = Target(
            "main > button:nth-of-type(1):nth-last-of-type(1)", exact=True, look=True, track=True, lost=lost
        )
        async with opened() as page:
            (reading,) = (await read(page, [target], picture=False, wait=False)).readings
        assert reading.unsure is expected
        lost = reading.lost or lost


async def test_a_banner_as_tall_as_the_window_stays_so_in_the_picture_of_a_change(load):
    html = f"""<body style="margin:0"><div id="a" style="height:100vh;background:red">Hello</div>
      {"<p>Some more text</p>" * 60}<p id="b">End</p>"""
    snapshot = await load(html, "#a", "#b", picture=True)
    assert snapshot.readings[0].box == (0, 0, 1280, 800)
    image = Image.open(BytesIO(snapshot.picture)).convert("RGB")
    assert image.height > 1500
    assert image.getpixel((900, 700))[1] < 60 and image.getpixel((900, 900))[1] > 200
