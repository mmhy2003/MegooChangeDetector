# Milestone 11: Pictures Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The user watches a picture, or a box drawn on the page, for looking different, and hears about real differences only.

**Architecture:** The browser takes a screenshot of each such part, and the checker compares it with the one from the last change or from setup. Comparing is a module of its own that knows nothing about pages. A part that can't be compared today, because it's covered, moving or not loaded, is a problem and never a change.

**Tech Stack:** As in milestone 10. Pillow 13 moves from the tests into the app.

**Spec:** `docs/superpowers/specs/2026-12-27-choose-what-to-watch-design.md` (sections 3, 5, 6, 7, 8 "Pictures", 9)

## Global Constraints

- The Global Constraints of the earlier plans still apply. No real sites, no local models, and nothing is pushed unless the product owner says so.
- **Pictures from websites are only opened inside the browser's container.** The checker only opens JPEG files that the browser made, and only if they have the size it asked for.
- **What can't be compared is a problem and never a change.**
- "A little" is from 0.5% of the surface, "clearly" from 5%, "very" from 25%. "Clearly" is chosen at the start.
- A part or box is at most 4,000 px tall. A box lies within the first 10,000 px of the page.
- A check with such parts has 150 seconds, and 240 with a login. It always uses the full browser.
- Watches without such parts load the page as often as before.
- Every screen: no sideways scrolling, 44 px targets, WCAG AA, usable by keyboard and screen reader, at 280 to 1280 px, in light and dark.
- **Not in this milestone:** pictures inside alerts, sending pictures to AI, typing before a check.

## What the trials showed

Tried on 28 December 2026 with the app's own browser and made-up pages and photos.

**What can be seen,** in a box of 600 × 300 px, as part of the surface:

| Difference | Counted |
|---|---|
| The same page again, text moved by 1 px, slightly other letter spacing, a slightly other shade | 0% |
| Everything moved by half a pixel | 0.2% |
| A small price | 0.1%, so that's better watched as a number |
| Another title, another button colour, a badge, another paragraph | 1.2%, 2.4%, 2.5%, 3.3% |
| A photo over a quarter of it, another background | 27%, 91% |

**The image itself,** as part of its surface:

| Difference | Counted |
|---|---|
| Another size, quality or format, or as a background | 0% |
| A thumbnail of 120 px instead of the photo | 0.1% |
| A label that is part of the image, a slightly other crop | 5% |
| The same product in blue, in dark red, or moved | 13 to 15% |
| Another photo | 92% |

| Question | Result |
|---|---|
| Time for a screenshot of a part | 0.05 seconds, or 0.3 for 4,000 px |
| Time for comparing | 0.9 seconds for 1280 × 4,000 px, less for smaller ones |
| A banner as tall as the window, on a page of 10,000 px | Keeps its height |
| CSS animations | Stand still. Nothing to do |
| An animated GIF, drawn on a canvas | Always its first frame |
| A canvas on a page without scripts | Stays empty, so the image is shown as an image there |
| Something that changes every 6 seconds | Not seen after 4 seconds, but after 8 |
| A cookie bar | Is in the picture, over whatever is at the bottom of the first window |

## Where this differs from the design

| Design | This plan | Why |
|---|---|---|
| A new look has to be the same a few seconds later | The page is also loaded once more, at the first check and before a difference is believed. If the part looks different each time, it "keeps moving" | An advert that is another one at each visit holds still while it's there. It would alert at every check |
| Something that wasn't in the way when choosing is a problem | If something *was* in the way and is gone now, the new look quietly becomes the starting point | Otherwise accepting cookies would be told as a change |
| The app looks twice when a part is chosen | It looks at the whole page twice, and marks what moves. With a login, the first check finds out instead | A page with a login can only be shown after the app is sure that the user is signed in |
| Something in the way of a picture is a problem | Only for "it looks different" and boxes | "It's a different picture" compares the image by itself, so a popup in front of it doesn't matter |
| "It looks different" is for pictures and boxes | Also for embedded frames | What's inside a frame can't be read, and a box would not move with it |

## Review Focus

1. **Images that load late or in steps:** a grey or blurred placeholder first, loaded only when scrolled to, or missing once. (Tasks 2, 3)
2. **A page that isn't quite itself for one visit:** a style sheet or a font is missing, an advert is slow, a banner has pushed everything down. (Task 3)
3. **A part that changes its size:** by a pixel, by one line of text, to nothing, or to more than 4,000 px. (Tasks 1, 2)
4. **The starting picture is gone or old:** its file is missing, the backup was restored, the watch was edited during a check, duplicated, or 90 days have passed. (Task 3)
5. **Drawing on a phone:** a finger that means to scroll, a box at the edge of the page or of the window, zoomed in, and the phone folded meanwhile. (Task 4)

## File Structure

```
backend/app/pictures/compare.py          two screenshots: how much differs, and where
backend/app/pages/shots.py               a screenshot of a part, and whether it can be compared
backend/app/pages/js/page.js             also: an image by itself, what lies over a part, what hasn't loaded
backend/app/checks/{rules,decide,run}.py what a difference means, and keeping the starting picture
backend/app/pictures/store.py            knows who still needs a picture
frontend/src/components/chooser/box.tsx  drawing, moving and sizing a box
frontend/src/lib/box.ts                  its arithmetic
frontend/src/components/compared.tsx     before and after, next to each other
e2e/tests/pictures.spec.ts               a group of its own, "e2e_pictures"
```

---

### Task 1: Comparing two pictures

**Files:** Create `backend/app/pictures/compare.py`, `backend/tests/pictures/{__init__,photos,test_compare}.py`. Modify `backend/pyproject.toml`, `backend/uv.lock`

**Interfaces:**
- Produces:

```python
Level = Literal["little", "clearly", "very"]
LEVELS: dict[Level, float] = {"little": 0.005, "clearly": 0.05, "very": 0.25}
ALIKE = 0.005            # less than this is the same look

@dataclass(frozen=True)
class Difference:  share: float; places: list[Box]        # 0 to 1. At most 20 rectangles around what differs, in the larger picture

class Unusable(Exception)                                 # not a JPEG, damaged, or not of the expected size

def compare(before: bytes, after: bytes) -> Difference    # what can be seen
def is_another(before: bytes, after: bytes) -> bool       # two images by themselves, both 256 × 256
def check(jpeg: bytes, size: tuple[int, int]) -> None     # raises Unusable. Reads the size before decoding
# tests/pictures/photos.py, from the trial: photo(seed, w, h), product(colour, …), jpeg(image, quality, size)
```

**How**

- **`compare`:** a pixel only differs if no pixel within one step around it is the same, in both directions. That is `max(a − brightest around b, darkest around b − a)` and the same the other way round. The brightest and darkest around come from shifting the picture by one pixel, because Pillow's own filters take five times as long. The largest of the three colours counts. Then the mean of each 8 × 8 cell: from 12 of 255, the cell differs. `share` is the part of cells that do.
- **Other sizes:** compared from the top left. What only one of them has differs, except a strip of at most 2 px.
- **`is_another`:** both to 32 × 32. At least 3% of the pixels differ by more than 32. So a label inside the image, or another crop, counts as another picture.
- `places`: neighbouring cells are joined. If there are more than 20, the smallest are left out.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize(("change", "least", "most"), [
    ("nothing", 0, 0), ("saved as a JPEG again", 0, 0.002), ("moved by a pixel", 0, 0.002), ("a slightly other shade", 0, 0),
    ("a badge", 0.02, 0.04), ("a quarter", 0.24, 0.30), ("everything", 0.9, 1),
])
def test_how_much_differs(change, least, most)
def test_where_it_differs()                              # two places far apart, 30 small ones, one at the edge
def test_other_sizes()                                   # 2 px more: 0. A line more: that line. Half as tall: 0.5
@pytest.mark.parametrize("same", ["smaller", "worse quality", "a thumbnail", "a little brighter"])
def test_the_same_image(same)
@pytest.mark.parametrize("other", ["another photo", "another colour", "moved", "a label in it"])
def test_another_image(other)
def test_what_it_refuses()                               # PNG, half a file, nothing, a header that says 60,000 × 60,000
def test_it_is_quick()                                   # 1280 × 4,000 in less than 5 seconds
```

- [ ] **Step 2: Run them and see them fail.** Run: `scripts/test.sh backend`. Expected: FAIL, there is no `app.pictures.compare`.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run them again.** Expected: all pass.
- [ ] **Step 5: Commit** with the message `Compare two pictures`.

---

### Task 2: Taking the pictures

**Files:** Create `backend/app/pages/shots.py`, `backend/tests/pages/test_shots.py`. Modify `backend/app/pages/{reading,js/page.js}`, `testsite/testsite/{app,store}.py`, `testsite/tests/`, `backend/tests/pages/{conftest,test_reading}.py`

**Interfaces:**
- Consumes: `compare`, `is_another`, `check`, `ALIKE`.
- Produces:

```python
# reading.py
class Target:   box: Box | None = None                    # drawn on the page. Then selector is None
                shot: Literal["seen", "image"] | None = None
                first: bool = False                       # there's nothing to compare it with yet
class Reading:  shot: Shot | None = None

# shots.py
@dataclass(frozen=True)
class Shot:     image: bytes | None                       # None if there's trouble
                size: tuple[int, int]
                trouble: Literal["moves", "not_loaded"] | None = None
                covered: bool = False                     # by something in front that isn't part of it

async def take(page: Page, targets: Sequence[Target], same: Callable[[int, Shot], bool]) -> list[Shot | None]
def alike(kind: Literal["seen", "image"], one: Shot, other: Shot) -> bool

# testsite: PUT /control/picture/{name} with the bytes. GET /picture/{name} gives those if there are any
#           site.has_picture(name, jpeg) in conftest.py
```

**Rules**

- `read` reads all texts first, as today, and only then calls `take`. For a picture, the page is scrolled, and that can load more into a list.
- **For each part:** scroll to it if it's below the window, wait for its images for at most 5 seconds, scroll back to the top. Then a screenshot of its place on the whole page: JPEG, quality 90, animations stopped, at most the first 4,000 px. A part without a size has no `Shot`, and counts as missing.
- **`"image"`:** the largest picture in the part. An `img`, a CSS background and a video's `poster` are drawn alone on a white square of 256 × 256 px that lies in front of everything for a moment. On a page without scripts, that square contains the image itself instead of a canvas. An `svg` or `canvas` is photographed where it is, with everything else invisible, and then brought to 256 × 256.
- **`not_loaded`:** the image has failed, has no size, or is smaller than 8 px, which is a placeholder.
- **`covered`,** only for `"seen"`, because an image by itself has nothing in front of it: 25 points of the part are looked at. Those in the first window with the page at the top, the others with the page scrolled to them and without what is fixed to the window. If something that `isInFront`, and is neither in the part nor around it, is at 3 or more of them, it's covered.
- **When it's calm:** a shot for which `same` is true needs no second look. Otherwise it's taken again after 4 seconds, until two in a row are alike, or three if `first`, 4 and 5 seconds apart. At most 5 looks. After that it `moves`.
- **A box** that doesn't fit on the page any more has the text `None`, like something that isn't there.
- **The picture of the whole change** (`_take_picture`) is taken the same way: from the page at its top, not from a taller window. The area it shows is scrolled through first. If the browser doesn't manage in 12 seconds, the old way is used.

- [ ] **Step 1: Write the failing tests**

```python
# test_shots.py
async def test_the_image_alone()                         # behind a label, cropped by its style, as a background, a poster, an svg; each alike to itself at another size
async def test_a_page_with_strict_rules_or_without_scripts()
async def test_what_can_be_seen()                        # with its label. A box over two parts. Far down. Loaded only when scrolled to
async def test_images_that_come_late()                   # a placeholder for 2 seconds, one that stays, one that fails, one that is missing only the first time
async def test_what_moves()                              # a script every 0.3 s and every 6 s, a GIF as "seen". Not: a CSS animation, a GIF as "image", a spinner that ends after 3 s
async def test_what_is_in_the_way()                      # a popup, a cookie bar at the bottom, a bar at the top over something far down (no), its own label (no), a popup that the part is in (no)
async def test_sizes()                                   # nothing, 5,000 px, a box below the end of the page
async def test_a_list_that_grows_by_scrolling_keeps_its_text()
# test_reading.py
async def test_a_banner_as_tall_as_the_window_stays_so_in_the_picture_of_a_change()
```

- [ ] **Step 2: Run them and see them fail.** Run: `scripts/test.sh pages testsite`.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `scripts/test.sh pages checks testsite`. Expected: all pass.
- [ ] **Step 5: Commit** with the message `Take pictures of parts of a page`.

---

### Task 3: Rules for pictures

**Files:** Modify `backend/app/checks/{rules,decide,run,problems,clean_up}.py`, `backend/app/watches/{models,schemas,service}.py`, `backend/app/changes/{models,schemas,routes}.py`, `backend/app/pictures/store.py`, `scripts/test-backup.{sh,py}`. Create `backend/migrations/versions/20261228_pictures_of_parts.py`. Tests in `backend/tests/{checks/{test_rules,test_decide,test_clean_up},watches/test_watches,changes/test_changes,pages/{test_checks,test_checks_with_login}}.py`

**Interfaces:**
- Consumes: `Shot`, `Target`, `compare`, `is_another`, `LEVELS`.
- Produces:

```python
RuleCode += "replaced" | "looks"                          # it's a different picture | it looks different. `wanted` is the Level for "looks"
SEES = ("replaced", "looks");  NEEDS_BROWSER = (*LOOKS, *SEES)

class Area:         box: list[int] | None                 # JSONB: x, y, width, height on the page
                    picture_id: UUID | None               # what it's compared with
class ChangedText:  before_picture_id, after_picture_id: UUID | None;  places: list[Box]      # JSONB, []
class AreaBefore:   picture: bytes | None                 # the starting picture. None: there's none, or its file is gone
                    browser: str                          # the version of the one that is running now
class Outcome:      places: tuple[Box, ...] = ()
class Verdict:      keep_shot: bool = False               # this look is the new starting point
class Decision:     troubles: dict[UUID, str]             # part -> the code of its problem. `missing` are those with "area_missing"
                    new_shots: dict[UUID, Shot]
def decide(areas, readings, earlier: Sequence[Reading] | None = None) -> Decision    # earlier: from the first time the page was loaded

AreaIn / AreaOut:   box; AreaOut also picture_id
TextOut:            before_picture, after_picture: PictureOut | None; places: list[Box]
PROBLEMS:
  "part_covered":  ("Something is in the way of “{detail}”", "Get the page ready again, and close it.")
  "part_moves":    ("“{detail}” keeps moving", "It can't be compared like that. Hide what moves, or watch something else.")
  "not_loaded":    ("The picture in “{detail}” didn't load", "The next check tries again. If this stays, look at the page.")
```

**What is accepted.** A box needs whole numbers, a width and height from 16 px, `x + width` up to 1280, a height up to 4,000, an end up to 10,000, the rule "looks" and no selector: 422 `unusable_box`. "looks" needs a level, `clearly` if none was sent. The whole page can't be compared as a picture: 422 `needs_a_part`. `box` belongs to `STARTS_OVER`.

**Rules**

- **What a part remembers:** `picture_id` and `known = {"browser": version, "covered": bool}`. The picture is a row and a file like the others, so cleaning up and backups work as they do.
- **The first time:** the look is kept, and the page is loaded once more to see that it stays the same.
- **"replaced"** tells if `is_another`: "Product picture is different". **"looks"** tells from its level on: "Banner looks different (12%)", at least 1%. Then the new look is the starting point. A smaller difference changes nothing, so small steps add up.
- **Before a difference is believed,** the page is loaded once more, as for something that is gone. Not alike the second time either: `part_moves`. The same as the starting picture: nothing has happened.
- **Quietly a new starting point:** if it was covered when it was kept and isn't now, or if the browser's version is another one and less than 5% differs.
- **Covered** now and not when it was kept: `part_covered`. `not_loaded` and `part_covered` load the page once more first. `part_moves` within one visit doesn't.
- **Other parts go on.** Their texts are compared and their changes told, while one part has a problem. If there are several problems, the first of `area_missing`, `part_covered`, `not_loaded`, `part_moves` is shown, with the names of its parts.
- **With a login,** a difference or a trouble makes the check sure that the user is still signed in, as other changes do.
- **A starting picture whose file is gone** counts as the first time.
- **Editing** what a part is about drops its picture. A duplicate starts without one. `store.unused()` knows about `Area.picture_id` and the two of `ChangedText`. After 90 days, those of a change go with its others, but a starting picture stays.
- Comparing runs in a thread, so that other checks don't wait.
- An old picture that nobody needs any more is removed at once, as the picture of the page is.

- [ ] **Step 1: Write the failing tests**

```python
# test_rules.py, test_decide.py
def test_each_level_with_a_near_miss()                   # 4% and 6% with "clearly", and so on
def test_small_steps_add_up()                            # 2% at each check with "clearly": told at the third
def test_what_quietly_starts_over()                      # a new browser with 3%, and with 8%, which is told. Uncovered
def test_troubles_and_which_one_is_shown()
# test_checks.py
async def test_the_same_image_with_a_new_address_size_and_quality(…)     # and then another one
async def test_a_box_over_a_banner(…)                    # told once, with both pictures and the place
async def test_an_advert_that_is_another_one_each_time(…)                # a problem from the first check on, never a change. Hidden: neither
async def test_a_page_without_its_styles_once(…)         # nothing
async def test_a_popup_over_the_picture(…)               # a problem, and the price next to it is still told. Closed by a step: solved
async def test_a_cookie_bar_that_was_there_when_it_was_chosen(…)
async def test_a_picture_that_does_not_load(…)           # once: nothing. Always: a problem
async def test_the_file_of_the_starting_picture_is_gone(…)
async def test_how_often_the_page_is_loaded(…)           # nothing new: once. Without such parts: as before
async def test_a_careful_tap_and_a_new_look(…)           # tapped once in each check, told by the second
# test_checks_with_login.py
async def test_a_sign_in_page_is_not_a_new_look(…)
# test_watches.py, test_changes.py, test_clean_up.py
async def test_boxes_and_levels_that_make_no_sense(…);  async def test_what_starts_a_part_over(…);  async def test_a_copy_has_no_picture(…)
async def test_a_change_has_the_pictures_of_its_parts(…)
async def test_starting_pictures_stay(…)                 # after 91 days, and once the watch is deleted they go
```

- [ ] **Step 2: Run them and see them fail.** Run: `scripts/test.sh backend checks`.
- [ ] **Step 3: Implement.** Extend `test-backup.py` by a watch with a box and its starting picture.
- [ ] **Step 4: Run** `scripts/test.sh backend pages checks backup`, and `alembic check`. Expected: all pass, no differences.
- [ ] **Step 5: Commit** with the message `Tell when a part of a page looks different`.

---

### Task 4: Choosing pictures and drawing a box

**Files:** Create `frontend/src/components/chooser/box.tsx`, `frontend/src/lib/{box,box.test}.ts`, `e2e/tests/pictures.spec.ts`. Modify `frontend/src/components/{chooser/{chooser,panel,page-picture,rule-choice},watch-form}.tsx`, `frontend/src/lib/{types,rules,rules.test}.ts`, `backend/app/pages/{models,preview,ready,routes}.py`, the migration of task 3, `backend/tests/pages/{test_preview,test_ready}.py`, `scripts/test.sh`, `e2e/playwright.config.ts`

**Interfaces:**
- Consumes: the rules and `box` of task 3, `compare`.
- Produces:

```python
class Preview: moving: list[Box]                          # JSONB, []. What was different 5 seconds later. Also in PreviewOut
```
```ts
export type Box = [number, number, number, number];
export type Rule += { box: Box | null }                   // of a part that was drawn
type Kind += "box"
CHOICES.picture = ["replaced", "looks", "gone"]; CHOICES.box = ["looks"]; CHOICES.frame = ["gone", "looks"]
// box.ts, all within the picture of the page, and at most 4,000 px tall
startingBox(view: Box): Box                               // half as wide and tall as what can be seen, in its middle
moved(box, dx, dy, page): Box;  sized(box, corner, dx, dy, page): Box;  drawn(from, to, page): Box
```

**What moves**

- When the page is shown, the checker takes a second picture 5 seconds later, compares them, and adds `moving` to the preview. Choosing doesn't wait for it. It's left out if the user has opened the page to get it ready meanwhile, and with a login. A page that is open is looked at once more like that, 5 seconds after the last action.
- If what is selected overlaps with it and the rule is "looks": "This moves by itself, so it can't be compared. Hide the moving part under “Get it ready”, or choose something else." It can still be added.

**The panel**

- **"it looks different"** then asks "How much has to change?" with the choices **A little**, **Clearly** and **Very**, as radio buttons in one row. In a list the sentence is "it looks clearly different".
- Something taller than 4,000 px isn't offered "it looks different", with the reason: "This is too tall to compare as a picture. Draw a box instead."
- **Draw a box** is next to **Whole page**. Then the panel says "Box on the page", the size in pixels, "A box stays at its place. If something above it grows, it shows something else. Tapping on a part is safer.", the question "How much has to change?", and **Add**.
- Four number fields, **From the left**, **From the top**, **Width** and **Height**, under "Exact place", for everybody who can't or doesn't want to drag.

**The box**

- It appears in the middle of what can be seen. With a mouse, dragging on the page draws a new one.
- The corners have handles of 44 px that lie outside of a small box. Dragging a handle or the box never scrolls the page, everything else does. Near the edge, the page scrolls along.
- It can be focused: arrow keys move it by 10 px, with Shift they change its size, with Alt it's 1 px. Its name for screen readers is "Box, 300 by 200, 40 from the left, 520 from the top", and the new size is announced once it holds still.
- A box that is being watched is outlined like other parts, and **Change** lets it be moved.

**The form**

- A box is called "Box" and says "300 × 200 px on the page". A box that doesn't fit any more is drawn again under **Pick it again**, with "Draw “Box” again."
- With such a part, the form says that the page is always loaded in the browser.
- For a typed selector, both rules are among the choices.

- [ ] **Step 1: Write the failing tests**

```ts
// box.test.ts, rules.test.ts
test("a box stays on the page and within 4,000 px"); test("each corner, also past the opposite one"); test("where it starts, zoomed and scrolled")
test("sentences and choices for pictures, boxes and frames")
// pictures.spec.ts
test("a picture of a product, by touch at 280 px")        // the same image under another address: nothing. Another one: told
test("a box by touch at 280 px: drawn, sized, added, and told")
test("a box with the mouse, with only the keyboard, and with the fields")
test("dragging next to the box scrolls the page, and folding the phone keeps the box")
test("what moves is said, and hiding it helps")
test("changing the level or the box of a part that is being watched")
test("the chooser with a box is right at every size, in light and dark, with large text")
```
```python
async def test_what_moves_on_a_page(…)                    # test_preview.py: a slide show and not the rest. Shown before that's known. Opened meanwhile, and with a login: left out
async def test_what_moves_on_an_open_page(…)              # test_ready.py
```

- [ ] **Step 2: Run them and see them fail.** Run: `scripts/test.sh frontend pages e2e_pictures`.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `scripts/test.sh frontend pages e2e_pictures e2e_watching e2e_ready e2e_watches`. Expected: all pass. Look at screenshots at 280, 720 and 1280 px, in light and dark, and compare them with `docs/design/selector.html`.
- [ ] **Step 5: Commit** with the message `Choose pictures and draw boxes`.

---

### Task 5: Showing the difference

**Files:** Create `frontend/src/components/compared.tsx`. Modify `frontend/src/app/(app)/(changes)/changes/[id]/page.tsx`, `frontend/src/app/(app)/watches/[id]/page.tsx`, `frontend/src/lib/types.ts`, `e2e/tests/{pictures,every-screen}.spec.ts`

**Interfaces:**
- Consumes: `TextOut.before_picture`, `after_picture`, `places`, `AreaOut.picture_id`.
- Produces: `<Compared name before after places />`

**Rules**

- **On the page of a change,** a picture part shows **Before** and **After** next to each other, above the pictures of the page, instead of a comparison of texts. Below 480 px of width they are below each other. The differences are marked in both, in the colours of the pictures of the page. "It's a different picture" has no marks.
- Each opens in full size. Their descriptions: "Banner before the change", "Banner after the change". If a picture was removed after its time: "This picture isn't kept any more."
- A tall one is shown up to 480 px, from its first difference on.
- **On the page of a watch,** such a part shows what it's compared with, small, and the sentence of its rule. Before the first check: "No picture yet."
- The problems `part_covered` and `part_moves` have the button **Get it ready again**, as `step_failed` has.

- [ ] **Step 1: Write the failing tests**

```ts
test("a change of a box shows before and after, with the place marked")     // and both open in full size
test("a change with a picture and a price shows both")
test("the watch shows what it compares with, and what is in the way leads to getting ready")
// every-screen.spec.ts: the page of a change and of a watch, each with a picture part, wide and tall
```

- [ ] **Step 2: Run them and see them fail.** Run: `scripts/test.sh e2e_pictures e2e_screens`.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `scripts/test.sh frontend e2e_pictures e2e_screens e2e_changes`. Expected: all pass. Look at screenshots at 280, 720 and 1280 px, in light and dark.
- [ ] **Step 5: Commit** with the message `Show how a part looked before and after`.

---

### Task 6: Prove it

**Files:** `docs/PRD.md` (4.3, 4.4, 4.6, 8, "Later"), `README.md`, `docs/checklist.md`, `docs/findings/milestone-11.md`, `docs/superpowers/specs/2026-12-27-choose-what-to-watch-design.md` (what differs)

- [ ] **Step 1: An update of a real installation,** from `develop` to this branch, as in milestone 10. Expected: nothing is told by the update, checks take as long as before, `make backup` and `make restore` bring a box and its starting picture back.
- [ ] **Step 2: Try to break it** the way real pages do: the Review Focus, by hand and with small scripts against the running app. And 100 checks in a row of each of these, side by side: a page with a slide show, one with an advert, and a lazy gallery. No change is told. Write down what happened.
- [ ] **Step 3: Update the documents.** The design's list in section 9 is gone through, point by point, and each has a test. The README loses "A picture can only be watched for disappearing and coming back so far". The checklist gets a shop with a product picture, a box around a banner, and a page with adverts.
- [ ] **Step 4: Run everything.** Run: `make lint` and `make test`. Expected: all 20 groups pass.
- [ ] **Step 5: Commit** with the message `Milestone 11: prove it, and say what changed`.

---

## After the last task

A fresh reviewer reads the whole branch, with the Review Focus above. Then the product owner decides about merging. With this, all of the design is built.
