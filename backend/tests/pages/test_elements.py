import pytest

from app.pages.elements import look_around, pickable
from app.pages.reading import Target, read

ORDER = """<header><nav><a href="#">Home</a></nav></header>
<div class="css-1x2y3z"><div><p>Order</p><p>14 January</p></div><div><p>Status</p><p>Confirmed</p></div></div>
<ul><li>One</li><li>Two</li><li>Three</li></ul>"""


async def picked(page, text):
    """What tapping on this text selects: the smallest element with it."""
    return [e for e in await pickable(page) if e.text == text][-1]


async def text_of(page, selector):
    """What a watch reads for something that was picked."""
    return (await read(page, [Target(selector, exact=True)], picture=False, wait=False)).readings[0].text


async def test_picked_selectors_find_exactly_their_element(opened, site):
    rows = "".join(f"<tr><td>row {n}</td><td><b>{n}</b> <i>EUR</i></td></tr>" for n in range(60))
    await site.shows(f"{ORDER}<main><table>{rows}</table></main>")
    async with opened() as page:
        elements = await pickable(page)
        assert len(elements) > 250
        for element in elements:
            found = await page.locator(element.selector).count()
            assert found == 1, element
            assert (await text_of(page, element.selector))[:200] == element.text, element


async def test_elements_know_what_they_are_inside(opened, site):
    await site.shows('<body style="margin:0"><section id="s"><p>14 January</p><p>x</p></section>')
    async with opened() as page:
        elements = await pickable(page)
    date = next(e for e in elements if e.text == "14 January")
    assert elements[date.parent].selector == "#s"
    assert date.box[2:] == (1280, date.box[3])


@pytest.mark.parametrize(
    ("html", "selector"),
    [
        ('<p id="date">x</p>', "#date"),
        ('<p id="ember12345" class="date">x</p>', "p.date"),
        ('<p id=":r1:" data-testid="date">x</p>', '[data-testid="date"]'),
        ('<p itemprop="price">x</p>', '[itemprop="price"]'),
        ("<div>a</div><h1>x</h1>", "h1"),
        ('<p class="css-1x2y3z flex delivery-date">x</p><p class="flex">y</p>', "p.delivery-date"),
        (
            '<div id="order"><span>a</span><span>x</span></div>',
            "#order > span:nth-of-type(2):nth-last-of-type(1)",
        ),
        ("<ul><li>a</li><li>x</li></ul>", "ul > li:nth-of-type(2)"),
    ],
)
async def test_picks_the_steadiest_selector(opened, site, html, selector):
    await site.shows(html)
    async with opened() as page:
        assert (await picked(page, "x")).selector == selector


async def test_two_elements_with_the_same_id(opened, site):
    await site.shows('<p id="date">a</p><p id="date">x</p>')
    async with opened() as page:
        assert await text_of(page, (await picked(page, "x")).selector) == "x"


@pytest.mark.parametrize("wrap", ["{}", '<div id="order">{}</div>', "<main>{}</main>"])
async def test_a_banner_above_never_makes_another_element_count(opened, site, wrap):
    await site.shows(wrap.format(ORDER))
    async with opened() as page:
        selector = (await picked(page, "14 January")).selector
    for banner in ("<div>Sale!</div>", "<p>We use cookies</p>", "<div><div><p>a</p><p>b</p></div></div>"):
        await site.shows(banner + wrap.format(ORDER))
        async with opened() as page:
            # Found, or honestly not found. Never something else.
            assert await text_of(page, selector) in ("14 January", None), banner
    if wrap != "{}":
        await site.shows("<div>Sale!</div>" + wrap.format(ORDER))
        async with opened() as page:
            assert await text_of(page, selector) == "14 January"


@pytest.mark.parametrize(
    ("html", "added"),
    [
        ('<p>On <span class="delivery">x</span></p>', '<p class="ad"><span class="delivery">Sale</span></p>'),
        ("<ul><li>One</li><li>x</li></ul>", "<ul><li>Home</li><li>Shop</li></ul>"),
        (
            "<table><tr><td>Price</td><td>x</td></tr></table>",
            "<table><tr><td>Big</td><td>Offers</td></tr></table>",
        ),
        ("<h1>x</h1>", "<h1>Big winter sale</h1>"),
        ('<b data-id="price">x</b>', '<b data-id="price">99 EUR</b>'),
    ],
)
async def test_a_look_alike_above_never_counts(opened, site, html, added):
    await site.shows(html)
    async with opened() as page:
        selector = (await picked(page, "x")).selector
        assert await text_of(page, selector) == "x"
    await site.shows(added + html)
    async with opened() as page:
        assert await text_of(page, selector) in ("x", None)


@pytest.mark.parametrize(
    "name", ["font-bold", "text-lg", "Price_value__kXmPq", "css-abcdef", "sc-bdVaJa", "underline"]
)
async def test_names_from_styling_tools_are_not_used(opened, site, name):
    await site.shows(f'<p class="{name}">x</p>')
    async with opened() as page:
        assert name not in (await picked(page, "x")).selector


async def test_wrappers_that_are_not_drawn_themselves(opened, site):
    # display: contents has no box of its own, but what's inside is there.
    await site.shows('<div id="w" style="display:contents"><p>Hello</p><p>World</p></div>')
    async with opened() as page:
        assert [e.text for e in await pickable(page)] == ["Hello", "World"]
        snapshot = await read(page, ["#w"], picture=True, wait=False)
    assert snapshot.readings[0].text == "Hello\nWorld"
    assert snapshot.readings[0].box[3] > 30


async def test_enormous_pages_can_be_picked_from(opened, site):
    await site.shows("<main>" + "<div><p>word</p></div>" * 20_000 + "</main>")
    async with opened() as page:
        assert len(await pickable(page)) <= 5000


EMPTY = """<main><h2>Dates</h2><div id="slots" class="css-1x free-slots"></div><p>After</p></main>
<div class="css-1x2y"></div><div id="logo"><img src="x.png"></div><div id="field"><input></div>
<ul class="results"></ul><div id="outer"><div id="inner"></div></div><div id="gone" style="display:none"></div>"""


async def test_empty_places_are_found_but_not_pickable(opened, site):
    await site.shows(EMPTY)
    async with opened() as page:
        elements, empty = await look_around(page)
    assert [(place.selector, place.hint) for place in empty] == [
        ("#slots", "slots free-slots"),
        ("ul.results", "results"),
        ("#outer", "outer"),
    ]
    assert elements[empty[0].parent].tag == "main"
    assert [e.text for e in elements[: empty[0].at]] == ["Dates\nAfter", "Dates"]
    assert not {"#slots", "#outer", "#inner"} & {e.selector for e in elements}


KINDS = """<main><h1>Trail shoe</h1><p id="price">$1,299.00</p><p id="old">$49.00 $69.00</p>
<p id="long">We have sold more than 20,000 of these since we began, and people like them</p>
<ul id="ul"><li>One</li><li>Two</li></ul>
<div id="cards"><div class="card">A</div><div class="card">B</div><div class="card">C</div></div>
<div id="mixed"><h2>A</h2><p>B</p><footer>C</footer></div>
<p id="words"><span>a</span> <span>b</span> <span>c</span></p>
<div id="gallery"><img src="/picture/1"><img src="/picture/2"><img src="/picture/3"></div>
<figure><img id="shoe" src="/picture/shoe" alt=""><figcaption>From the side</figcaption></figure>
<a id="link" href="#"><img id="hat" src="/picture/hat" alt="A red  hat"></a>
<svg id="chart" width="80" height="80" aria-label="Sales"><path d="M0 0L9 9"/></svg>
<div id="wall" style="height:60px;background:url(/picture/wall)" title="Our shop"></div>
<div id="slots" style="height:80px"></div><img id="icon" src="/picture/icon?size=16"></main>"""


async def test_kinds_and_descriptions(opened, site):
    await site.shows(KINDS)
    async with opened() as page:
        found = {e.selector: e for e in await pickable(page)}
    kinds = {
        name: found[name].kind for name in ("h1", "#price", "#mixed", "#words", "#ul", "#cards", "#gallery")
    }
    assert kinds == {
        "h1": "text",
        "#price": "text",
        "#mixed": "text",
        "#words": "text",
        "#ul": "list",
        "#cards": "list",
        "#gallery": "list",
    }
    labels = {
        name: (found[name].kind, found[name].label)
        for name in ("#shoe", "#link", "#hat", "#chart", "#wall", "#slots")
    }
    assert labels == {
        "#shoe": ("picture", "From the side"),
        "#link": ("picture", "A red hat"),
        "#hat": ("picture", "A red hat"),
        "#chart": ("picture", "Sales"),
        "#wall": ("picture", "Our shop"),
        "#slots": ("empty", "slots"),
    }
    assert "#icon" not in found
    assert "svg" not in str([s for s in found if "path" in s])  # not what a drawing is made of


async def test_a_number_is_only_offered_when_there_is_one(opened, site):
    await site.shows(KINDS)
    async with opened() as page:
        found = {e.selector: e.number for e in await pickable(page)}
    assert found["#price"] == {"value": "1299.00", "other": None, "point": "."}
    assert found["#old"] is found["#long"] is found["h1"] is found["#shoe"] is None


async def test_every_picture_and_empty_place_can_be_found_again(opened, site):
    await site.shows(KINDS.replace(' id="', ' data-x="'))
    async with opened() as page:
        for element in await pickable(page):
            assert await page.locator(element.selector).count() == 1, element
