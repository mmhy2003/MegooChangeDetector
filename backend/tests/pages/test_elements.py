import pytest

from app.pages.elements import pickable
from app.pages.reading import read

ORDER = """<header><nav><a href="#">Home</a></nav></header>
<div class="css-1x2y3z"><div><p>Order</p><p>14 January</p></div><div><p>Status</p><p>Confirmed</p></div></div>
<ul><li>One</li><li>Two</li><li>Three</li></ul>"""


async def picked(page, text):
    """What tapping on this text selects: the smallest element with it."""
    return [e for e in await pickable(page) if e.text == text][-1]


async def text_of(page, selector):
    return (await read(page, [selector], picture=False, wait=False)).readings[0].text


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


async def test_enormous_pages_can_be_picked_from(opened, site):
    await site.shows("<main>" + "<div><p>word</p></div>" * 20_000 + "</main>")
    async with opened() as page:
        assert len(await pickable(page)) <= 5000
