import asyncio
import io
from base64 import b64encode
from dataclasses import replace

import pytest
from PIL import Image

from app.pages import shots
from app.pages.loading import Pass, open_page
from app.pages.reading import Target, read
from app.pages.step import Hide, Hop, Tap
from app.pages.steps import Prepared, finish
from app.pictures.compare import compare, is_another
from tests.pictures.photos import BLUE, RED, jpeg, photo, product

IMAGE = Target("#a", True, shot="image", first=False)
SEEN = replace(IMAGE, shot="seen")
STYLE = "<body style='margin:0;background:#fff'>"
POPUP = """<div id="popup" style="position:fixed;inset:20px 200px;background:#eee;z-index:9">Our offers!
  <button onclick="popup.remove()">No thanks</button></div>"""


@pytest.fixture(autouse=True)
def _in_less_time(monkeypatch):
    monkeypatch.setattr(shots, "WAITS", (1.5, 2, 1.5, 2))
    monkeypatch.setattr(shots, "LOADED_WITHIN", 3)


@pytest.fixture
def take(opened, site):
    """Shows some HTML and takes a picture of each target."""

    async def take(html, *targets, same=lambda i, shot: True, page=None, **more):
        async def look(page):
            read_ = await read(page, list(targets), picture=False, same_shot=same, **more)
            return [reading.shot for reading in read_.readings]

        if page:
            return await look(page)
        await site.shows(STYLE + html)
        async with opened() as page:
            return await look(page)

    return take


def differs(one, other):
    return compare(one.image, other.image).share


# An image by itself


async def test_the_image_alone(take, site):
    """However the page shows it."""
    picture = photo(1)
    large, small = (
        await site.has_picture(jpeg(picture)),
        await site.has_picture(jpeg(picture, 50, (300, 225)), "s"),
    )
    ways = [
        f'<img id="a" src="{small}" width="150">',
        f'<img id="a" src="{large}" style="width:300px;height:100px;object-fit:cover">',
        f'<a id="a"><img src="{large}?sig=1"></a>',
        f'<div style="position:relative"><img id="a" src="{large}"><b style="position:absolute;inset:0;background:red">-20%</b></div>',
        f'<div id="a" style="width:200px;height:200px;background:url({large}) center/cover"></div>',
        f'<video id="a" poster="{large}" width="300" height="200"></video>',
        f'<style>* {{ filter: none; max-width: 90px }} canvas, img {{ opacity: .5 }}</style><img id="a" src="{large}">',
        f'<img id="a" src="{large}">{POPUP}',
    ]
    plain, *others = [(await take(html, IMAGE))[0] for html in [f'<img id="a" src="{large}">', *ways]]
    assert plain.trouble is None
    assert plain.size == (512, 384)  # in its own proportions
    for way, other in zip(ways, others, strict=True):
        assert not other.trouble and not other.covered, way
        assert not is_another(plain.image, other.image), way
    another = await site.has_picture(jpeg(photo(2)))
    (shot,) = await take(f'<img id="a" src="{another}">', IMAGE)
    assert is_another(plain.image, shot.image)


async def test_drawings_alone(take):
    def lamp(colour, size=100, label=""):
        return f"""<style>.lamp {{ fill: {colour} }}</style><p>Lamp</p><div style="position:relative">
          <svg id="a" class="lamp" width="{size}" height="{size}" viewBox="0 0 10 10"><circle cx="5" cy="5" r="4"/></svg>{label}</div>"""

    label = '<b style="position:absolute;left:0;top:0;background:black">SALE NOW</b>'
    first, larger, labelled, other = [
        (await take(html, IMAGE))[0]
        for html in (lamp("red"), lamp("red", 200), lamp("red", label=label), lamp("blue"))
    ]
    assert not is_another(first.image, larger.image)
    assert not is_another(first.image, labelled.image)
    assert is_another(first.image, other.image)


async def test_a_drawing_that_has_no_size_of_its_own(take, site):
    for colour in ("red", "blue"):
        svg = f'<svg xmlns="http://www.w3.org/2000/svg"><rect width="100%" height="100%" fill="{colour}"/></svg>'
        await site.shows(svg, name=f"{site.name}-{colour}", headers={"content-type": "image/svg+xml"})
    red, blue = [
        (await take(f'<img id="a" width="90" src="/page/{site.name}-{colour}">', IMAGE))[0]
        for colour in ("red", "blue")
    ]
    assert is_another(red.image, blue.image)


async def test_the_page_is_as_before_afterwards(opened, site):
    address = await site.has_picture(jpeg(photo(1)))
    await site.shows(
        f'{STYLE}<img id="a" src="{address}"><svg id="b" width="50" height="50"><rect width="50" height="50"/></svg>'
    )
    async with opened() as page:
        before = await page.evaluate("document.documentElement.outerHTML")
        await read(
            page, [IMAGE, replace(IMAGE, selector="#b")], picture=False, same_shot=lambda i, shot: True
        )
        assert await page.evaluate("document.documentElement.outerHTML") == before


async def test_a_page_with_strict_rules(opened, site):
    address = await site.has_picture(jpeg(photo(1)))
    rules = "default-src 'none'; img-src 'self'; require-trusted-types-for 'script'"
    await site.shows(f'<img id="a" src="{address}">', headers={"content-security-policy": rules})
    async with opened() as page:
        (reading,) = (await read(page, [IMAGE], picture=False, same_shot=lambda i, shot: True)).readings
    assert not is_another(reading.shot.image, jpeg(photo(1)))


async def test_a_page_without_scripts(chrome, site):
    """As the ones from FlareSolverr. Its images are inside of it: the browser takes such a page for one from the
    internet, and doesn't let it load anything from a private address, which the test site has."""
    address = f"data:image/jpeg;base64,{b64encode(jpeg(photo(1))).decode()}"
    html = f'{STYLE}<img id="a" src="{address}"><div id="b" style="width:99px;height:99px;background:url({address})"></div>'
    targets = [IMAGE, replace(IMAGE, selector="#b"), SEEN]
    async with open_page(await chrome.browser(), site.url, False, with_=Pass(None, [], html)) as page:
        found = await read(page, targets, picture=False, same_shot=lambda i, shot: True)
    one, other, seen = [reading.shot for reading in found.readings]
    assert not is_another(one.image, jpeg(photo(1))) and not is_another(other.image, jpeg(photo(1)))
    assert compare(seen.image, jpeg(photo(1))).share < 0.02


# What can be seen


async def test_what_can_be_seen(take, site):
    address = await site.has_picture(jpeg(photo(1, 400, 300)))
    html = f"""<div style="height:3000px"></div><div id="a" style="position:relative;width:400px;height:300px">
      <img src="{address}" loading="lazy"><b style="position:absolute;left:0;top:0;width:100px;height:100px;background:red;z-index:200"></b></div>"""
    box = replace(SEEN, selector=None, box=(0, 2950, 400, 350))
    element, drawn = await take(html, SEEN, box)
    assert element.size == (400, 300) and drawn.size == (400, 350)
    assert not element.covered  # its own label
    assert 0.07 < compare(jpeg(photo(1, 400, 300)), element.image).share < 0.12  # the label
    page = Image.new("RGB", (400, 350), "white")
    page.paste(Image.open(io.BytesIO(element.image)), (0, 50))
    assert compare(jpeg(page), drawn.image).share < 0.01


async def test_sizes(take, monkeypatch):
    html = """<div id="none"></div><div id="hidden" style="visibility:hidden;height:20px">x</div>
      <div id="tall" style="height:5000px;background:#def"></div><div id="wide" style="width:3000px;height:20px;margin-left:900px">x</div>"""
    targets = [replace(SEEN, selector=name) for name in ("#missing", "#none", "#hidden", "#tall", "#wide")]
    inside, outside = (replace(SEEN, selector=None, box=(100, y, 200, 100)) for y in (1000, 9000))
    missing, none, hidden, tall, wide, fits, below = await take(html, *targets, inside, outside)
    assert missing is none is hidden is below is None
    assert (tall.size, wide.size, fits.size) == ((1280, 4000), (380, 20), (200, 100))


async def test_a_list_that_grows_by_scrolling_keeps_its_text(opened, site):
    await site.shows(f"""{STYLE}<ul id="list"><li>One</li></ul><div style="height:2000px"></div><div id="a" style="height:50px">Foot</div>
      <script>addEventListener("scroll", () => {{ const li = document.createElement("li"); li.textContent = "More"; list.prepend(li) }})</script>""")
    async with opened() as page:
        found = await read(page, [Target("#list"), SEEN], picture=False, same_shot=lambda i, shot: True)
    assert found.readings[0].text == "One"
    assert found.readings[1].shot.image


# Images that come late, or not


@pytest.mark.parametrize("target", [IMAGE, SEEN], ids=["image", "seen"])
async def test_images_that_come_late(take, site, target):
    address = await site.has_picture(jpeg(photo(1, 400, 300)), delay=1.5)
    dot = "data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7"
    slow = f'<div style="height:1500px"></div><img id="a" loading="lazy" width="400" height="300" src="{address}">'
    swapped = f"""<img id="a" width="400" height="300" src="{dot}">
      <script>setTimeout(() => a.src = "{address}", 1500)</script>"""
    for html in (slow, swapped):
        (shot,) = await take(html, target)
        assert shot.trouble is None
        assert not is_another(shot.image, jpeg(photo(1, 400, 300)))
    for html in (
        f'<img id="a" width="400" height="300" src="{dot}">',
        '<img id="a" width="400" height="300" src="/nowhere">',
    ):
        (shot,) = await take(html, target)
        assert (shot.trouble, shot.image) == ("not_loaded", None)


async def test_images_in_a_part_that_fail(take):
    def banner(size):
        return f'<div id="a" style="width:600px;height:300px;background:#def"><img src="/nowhere?1" width="{size}" height="{size}">Sale</div>'

    small, larger = [(await take(banner(size), replace(SEEN, level="clearly")))[0] for size in (50, 200)]
    assert (small.trouble, small.missing) == (None, ())  # can't make a difference
    assert (larger.trouble, larger.missing) == (None, ("/nowhere",))


async def test_images_that_never_answer_are_waited_for_together(take, site):
    address = await site.has_picture(jpeg(photo(1)), delay=60)
    html = "".join(f'<img id="i{n}" src="{address}?{n}" width="200" height="100">' for n in range(8))
    targets = [Target(f"#i{n}", True, shot=kind) for n in range(4) for kind in ("image", "seen")]
    start = asyncio.get_running_loop().time()
    found = await take(html, *targets, same=never)
    assert [shot.trouble for shot in found] == ["not_loaded"] * 8
    assert asyncio.get_running_loop().time() - start < 30  # 10 of them until the page counts as quiet


async def test_a_thin_image_and_a_part_without_one(take, site):
    thin = await site.has_picture(jpeg(photo(1, 4, 300)))
    html = f'<img id="a" src="{thin}" width="600" height="300">'
    assert [shot.trouble for shot in await take(html, IMAGE, SEEN)] == [None, None]
    assert await take('<div id="a" style="width:300px;height:200px">Sold out</div>', IMAGE) == [None]


async def test_with_patience_it_waits_for_something_late(take, monkeypatch):
    """The page was loaded once more, because it had looked different."""
    monkeypatch.setattr(shots, "WAITS", (1, 2, 4, 5))
    late = """<div id="a" style="width:300px;height:100px;background:#def"></div>
      <script>setTimeout(() => a.style.background = "red", 10_000)</script>"""
    red = jpeg(Image.new("RGB", (300, 100), "red"))

    def same(i, shot):
        return compare(shot.image, red).share < 0.05

    quick, patient = [
        (await take(late, target, same=same))[0] for target in (SEEN, replace(SEEN, patient=True))
    ]
    assert (same(0, quick), same(0, patient)) == (False, True)
    (moving,) = await take(MOVING.format(every=430), replace(SEEN, patient=True), same=never)
    assert moving.trouble == "moves"


# Whether it holds still


def never(i, shot):
    return False


MOVING = """<div id="a" style="width:300px;height:100px">0</div>
  <script>let i = 0; setInterval(() => a.style.background = `hsl(${{i++ * 47}} 90% 50%)`, {every})</script>"""


async def test_what_moves(take):
    first = replace(SEEN, first=True)
    (quick,) = await take(MOVING.format(every=430), SEEN, same=never)
    assert (quick.trouble, quick.image) == ("moves", None)
    # Looked at after 0, 1.5 and 3.5 seconds, or longer
    (slow,) = await take(MOVING.format(every=2300), first, same=never)
    assert slow.trouble == "moves"


def animated(*colours, every):
    """A GIF."""
    first, *others = [Image.new("RGB", (200, 150), colour) for colour in colours]
    file = io.BytesIO()
    first.save(file, "GIF", save_all=True, append_images=others, duration=every, loop=0)
    return file.getvalue()


@pytest.mark.parametrize("every", [150, 350, 700, 1100])
async def test_what_flickers_between_two_looks(take, site, every):
    """Two looks that are seconds apart can be the same by chance."""
    gif = await site.has_picture(animated("red", "blue", "lime", "black", "yellow", every=every))
    shots = await take(f'<img id="a" src="{gif}">', SEEN, replace(SEEN, first=True), same=never)
    assert [shot.trouble for shot in shots] == ["moves"] * 2


async def test_what_does_not_move(take, site):
    gif = await site.has_picture(animated("red", "lime", "blue", every=350))
    turning = """<style>@keyframes turn { to { transform: rotate(1turn) } }</style>
      <div id="a" style="width:200px;height:50px"><div style="width:50px;height:50px;background:red;animation:turn 1s linear infinite"></div></div>"""
    settles = (
        MOVING.format(every=400)
        + "<script>setTimeout(() => { for (let n = 0; n < 99; n++) clearInterval(n) }, 1800)</script>"
    )
    for html, target in ((turning, SEEN), (f'<img id="a" src="{gif}">', IMAGE), (settles, SEEN)):
        (shot,) = await take(html, target, same=never)
        assert shot.trouble is None, html


async def test_only_what_is_new_is_looked_at_again(take):
    looks = []

    def same(i, shot):
        looks.append(i)
        return i == 0

    html = '<p id="a">One</p><p id="b">Two</p>'
    await take(html, SEEN, replace(SEEN, selector="#b"), same=same)
    assert looks == [0, 1, 1]


# What is in the way

FAR = (
    '<div style="height:1800px"></div><div id="a" style="width:400px;height:200px;background:#def">Far</div>'
)
NEAR = '<div id="a" style="width:400px;height:700px;background:#def">Near</div>'
BAR = '<div style="position:fixed;left:0;right:0;{at}:0;height:{height}px;background:#222;color:#fff">We use cookies</div>'
TEXT = "<p>" + "Something to read. " * 40 + "</p>"


@pytest.mark.parametrize(
    ("html", "covered"),
    [
        (NEAR + POPUP, True),
        (NEAR, False),
        (f'{NEAR}<div style="position:fixed;inset:0"></div>', True),
        ('<div style="height:600px"></div>' + NEAR + BAR.format(at="bottom", height=200), True),
        (FAR + BAR.format(at="top", height=300), False),
        (FAR + '<div style="position:absolute;top:1700px;left:0;width:900px;height:400px;z-index:999;background:red">x</div>', True),
        (f'<div style="position:fixed;inset:0;background:#fff;z-index:9">{NEAR}</div>', False),
        (f'<dialog id="d">{NEAR}</dialog><script>d.showModal()</script>', False),
        (NEAR + POPUP.replace("inset:20px 200px", "right:0;top:0;width:300px;height:200px"), False),
    ],
    ids=["a popup", "nothing", "a veil", "a bar at the foot of the window", "a bar at its top", "a popup further down", "inside of a popup", "inside of a dialog", "a popup next to it"],
)  # fmt: skip
async def test_what_is_in_the_way(take, html, covered):
    (shot,) = await take(TEXT + html if "1700px" not in html else html + TEXT, SEEN)
    assert bool(shot.covered) is covered
    assert shot.image  # someone else decides what that means


async def test_a_popup_that_a_step_closes_meanwhile(opened, site):
    """It comes between two looks."""
    late = (
        f"<script>setTimeout(() => document.body.insertAdjacentHTML('beforeend', `{POPUP}`), 3200)</script>"
    )
    await site.shows(STYLE + TEXT + NEAR + late)
    steps = [
        Tap(path=[Hop(selector="#popup > button")], tag="button", words="No thanks", label="", needed=False)
    ]
    prepared = Prepared()
    async with opened() as page:
        found = await read(
            page,
            [replace(SEEN, first=True)],
            picture=False,
            same_shot=never,
            late=lambda: finish(page, steps, prepared),
        )
    (shot,) = [reading.shot for reading in found.readings]
    assert (shot.covered, shot.trouble) == ((), None)
    assert prepared.used == {0}


async def test_hidden_parts_stay_hidden(opened, site):
    html = f'{NEAR.replace("Near", "")}<div id="ad" class="advert" style="position:absolute;left:0;top:0;width:400px;height:300px;background:red"></div>'
    await site.shows(STYLE + html)
    hide = Hide(selector="#ad", tag="div", id="ad", classes=["advert"], words="")
    async with opened() as page:
        (reading,) = (
            await read(page, [SEEN], picture=False, same_shot=lambda i, shot: True, hide=[hide])
        ).readings
    assert compare(reading.shot.image, jpeg(Image.new("RGB", (400, 700), "#def"))).share == 0


async def test_many_parts_wait_together(take):
    html = "".join(f'<p id="p{i}" style="height:30px">{i}</p>' for i in range(20))
    start = asyncio.get_running_loop().time()
    found = await take(
        html, *(Target(f"#p{i}", True, shot="seen", first=True) for i in range(20)), same=never
    )
    assert all(shot.image for shot in found)
    assert asyncio.get_running_loop().time() - start < 100  # one by one, it would be far more


async def test_products_are_told_apart(take, site):
    red, blue = [await site.has_picture(jpeg(product(c)), str(c[0])) for c in (RED, BLUE)]
    one, other = [(await take(f'<img id="a" src="{src}">', IMAGE))[0] for src in (red, blue)]
    assert is_another(one.image, other.image) and differs(one, other)


async def test_what_is_in_the_way_has_a_name(take):
    """Which stays the same with every visit, or a new popup would look like the old header."""
    header = '<header class="site-head" style="position:fixed;inset:0 0 auto 0;height:300px;background:#cde">Shop</header>'
    chat = '<div id="chat-4711" class="chat-button flex" style="position:fixed;left:0;top:300px;width:400px;height:300px">Chat</div>'
    (alone,) = await take(TEXT + header + NEAR, SEEN)
    (both,) = await take(TEXT + header + NEAR + chat, SEEN)
    assert [name for name, _ in alone.covered] == ["header.site-head"]
    assert [name for name, _ in both.covered] == ["div.chat-button", "header.site-head"]
    assert all(5 <= places <= 15 for _, places in both.covered)


async def test_a_box_is_where_the_user_has_drawn_it(take, site):
    """Images above it that are only loaded when someone scrolls push everything down."""
    image = await site.has_picture(jpeg(photo(1, 400, 500)), delay=0.5)
    story = f'<div style="height:3000px">Text</div><img loading="lazy" src="{image}" style="display:block">'
    box = Target(None, box=(0, 7000, 300, 200), shot="seen")
    end = '<div style="height:200px;background:#00f"></div><p>End</p>'
    (shot,) = await take(f"{story}{story}{end}", box)
    assert compare(shot.image, jpeg(Image.new("RGB", (300, 200), "#00f"))).share == 0


async def test_a_white_logo(take, site):
    """On white, there would be nothing to see."""
    found = []
    for name, shape in (
        ("round", '<circle cx="50" cy="50" r="40" fill="#fff"/>'),
        ("flat", '<rect y="40" width="100" height="20" fill="#fff"/>'),
    ):
        svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100">{shape}</svg>'
        await site.shows(svg, name=f"{site.name}-{name}", headers={"content-type": "image/svg+xml"})
        found += await take(
            f'<body style="background:#123"><img id="a" src="/page/{site.name}-{name}">', IMAGE
        )
    assert is_another(found[0].image, found[1].image)
    white = await site.has_picture(jpeg(Image.new("RGB", (100, 100), "white")))
    (plain,) = await take(f'<img id="a" src="{white}">', IMAGE)
    assert not is_another(plain.image, jpeg(Image.new("RGB", (100, 100), "white")))
