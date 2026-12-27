"""What AI is offered on a real page, and that it can be watched afterwards."""

import re
from dataclasses import asdict

from app.ai.outline import chosen, outline
from app.pages.elements import look_around
from app.pages.reading import Target, read

SHOP = """<nav><a href="#">Home</a><a href="#">Offers</a></nav>
<main><h1>Trail shoe</h1><div class="price-box"><span>$129.00</span></div><p>Out of stock</p>
<div id="slots"></div><table><tr><th>Size</th><th>Left</th></tr><tr><td>42</td><td>3</td></tr></table>
<ul>{}</ul></main><footer>25,101 visitors</footer>"""


async def listed(page, wish="the price falls"):
    elements, empty = await look_around(page)
    return outline([asdict(e) for e in elements], [asdict(p) for p in empty], wish, 40_000)


async def test_every_part_of_the_list_can_be_read_again(opened, site):
    reviews = "".join(f"<li><b>Review {n}</b><p>Great grip</p></li>" for n in range(30))
    await site.shows(SHOP.format(reviews))
    async with opened() as page:
        text, places = await listed(page)
    assert "$129.00" in text and "empty now: slots" in text and "li: Review 29 Great grip" not in text
    async with opened() as page:
        targets = [Target(place.selector, exact=True) for place in places.values()]
        readings = (await read(page, targets, picture=False, wait=False)).readings
    assert [(r.text or "")[:200] if r.text is not None else None for r in readings] == [
        place.text for place in places.values()
    ]


async def test_an_empty_place_that_fills_up_is_noticed(opened, site):
    await site.shows(SHOP.format(""))
    async with opened() as page:
        text, places = await listed(page, "a slot opens")
    number = int(re.search(r"\[(\d+)\] empty now: slots", text)[1])
    (area,) = chosen({"areas": [{"part": number, "name": "Slots", "may_disappear": False}]}, places)
    target = Target(area.selector, area.exact)
    async with opened() as page:
        assert (await read(page, [target], picture=False)).readings[0].text == ""
    await site.shows(SHOP.format("").replace('id="slots">', 'id="slots"><b>3 March</b>'))
    async with opened() as page:
        assert (await read(page, [target], picture=False)).readings[0].text == "3 March"
