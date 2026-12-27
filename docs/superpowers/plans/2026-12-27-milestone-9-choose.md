# Milestone 9: Choose what to watch Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The user points at any part of a loaded page, on a screen made for that, and says when they want to hear about it: when a word appears, a price falls below a value, something disappears, or a list gets a new entry.

**Architecture:** Each area gets a rule. A check still reads the same areas; the page script now also says whether a part can be seen, which pictures are in it, and whether it's gone or only moved. A pure module turns two readings and a rule into "tell", "don't tell" or "ask AI". The picker becomes a full-window dialog over the watch form, so the form keeps its state.

**Tech Stack:** As in milestone 8. No new packages.

**Spec:** `docs/superpowers/specs/2026-12-27-choose-what-to-watch-design.md` (sections 3, 5, 7, 8 "Choose", 9)

## Global Constraints

- The Global Constraints of the earlier plans still apply. No real sites, no local models, and nothing is pushed unless the product owner says so.
- **Existing watches** go on as they are: "the text changes", and "May disappear" as it was.
- **A missed change is worse than an unnecessary alert,** and a problem is never reported as a change.
- "Gone" is only said when it's certain. Otherwise it's the problem "Can't find".
- Changing the address or the login starts every part over, without an alert. Changing what a part is told for, or its place, starts only that part over.
- The limit of 20 parts stays. The same part can be watched for two different things.
- Every screen: no sideways scrolling, 44 px targets, WCAG AA, usable by keyboard and screen reader, at 280 to 1280 px, in light and dark.
- **Not in this milestone:** the switch "Get it ready", taps, scrolling and hiding (10); "Draw a box", "it's a different picture" and "it looks different" (11). The screen doesn't mention them. A picture can only be watched for "it disappears or comes back".

## What the trials showed

Tried on 27 December 2026 with the app's own browser and pages of the test site, for a picture 10,000 px tall.

| Question | Result |
|---|---|
| Making the window as tall as the picture, as today | 1.3 to 3.3 seconds. But **a banner of `height: 100vh` grows with the window**: the page became 23,616 px tall instead of 14,416 |
| Asking for what's outside of the window (`full_page` with a `clip`) | 1 to 3.5 seconds, and the page stays as it is. The hanging that a comment in `reading.py` warns of didn't happen, with up to 600 images over the network |
| Pieces of 800 px | 3.3 to 6.4 seconds, and fixed headers are in every piece |
| Images with `loading="lazy"` | Only 28 of 136 were in the picture. **After scrolling through the page first, all were.** That takes 2 seconds, up to 8 with 600 images |
| Size of the file | 0.1 to 5 MB |

So a preview scrolls through first, asks for the whole picture, and falls back to today's way if that takes more than 12 seconds.

## Where this differs from the design

| Design | This plan | Why |
|---|---|---|
| "The number changes" is a choice for numbers | It's stored as "the text changes" | It does the same. "€49.00" to "€49.00 incl. VAT" is told as well, as today |
| A picture appears: one that wasn't there at the last check | If all addresses changed at once and there are as many pictures as before, nothing appeared | Sites give their images new addresses with every update |
| Empty places can be selected if they're large enough | Many have no height until something is in them. For those, the user selects what's around and "a word appears in it" or "something new is added" | There's nothing to tap |
| AI proposes the first choice for each kind of part | The same, but a list gets "something new is added" only if AI chose the list itself, not an entry | An entry is a text |

## Review Focus

1. **A page that loads only half,** once: a list with 10 of its 20 entries, an empty container, a slow price. No false "new", "gone" or "no number", and nothing is told twice afterwards. (Task 3)
2. **Numbers as they are on real pages:** "1.299", "1 299,00 €", "$1,299.00", "‎٤٩٫٥٠", "3 for 10", "-5 °C", a price next to a crossed-out one. A wrong reading would silently break the rule. (Task 1)
3. **Several parts in one check that disagree:** one rule says yes, one says no, AI is asked about a third and fails. One alert, the right sentence, nothing lost. (Task 4)
4. **Editing a watch while it's checked,** and changing a rule from the form without loading the page. The old memory of a part must never meet the new rule. (Tasks 3, 5)
5. **The chooser on a folded phone with a keyboard open,** and leaving it with the phone's back button: nothing is lost, and nothing is out of reach. (Task 5)

## File Structure

```
backend/app/checks/numbers.py            finds numbers in a text
backend/app/checks/rules.py              what a reading means for each rule. Pure
backend/app/checks/decide.py             all areas of one check, with the rules
backend/app/pages/js/page.js             also: seen, pictures, gone or moved, kinds of elements
backend/app/pages/preview.py             the tall picture
frontend/src/lib/rules.ts                which choices fit, and their words
frontend/src/components/chooser/
  chooser.tsx                            the dialog, its state and layout
  page-picture.tsx                       the picture, outlines, zoom (from picker.tsx)
  panel.tsx                              what's selected, the choice, what's being watched
  rule-choice.tsx                        "Tell me when", also used on the form
  use-preview.ts                         moved from picker/, unchanged
testsite/testsite/app.py                 GET /picture/{name}: an image whose address can vary
e2e/tests/choosing.spec.ts               in the group "watching"
```

`frontend/src/components/picker/` goes away.

---

### Task 1: Numbers in a text

**Files:** Create `backend/app/checks/numbers.py`, `backend/tests/checks/test_numbers.py`

**Interfaces:**
- Produces:

```python
type Point = Literal[".", ","]           # which sign stands before the decimals

@dataclass(frozen=True)
class Number:
    value: Decimal
    other: Decimal | None                # how else it could be read. None: it's clear
    point: Point | None                  # what this number shows about the page's way of writing. None: nothing

def numbers_in(text: str, point: Point | None = None) -> list[Number]
```

**Rules**

- Digits of any script count. `٫` is a decimal sign and `٬` separates thousands. Signs that steer the direction of text are skipped.
- Both `.` and `,` in one number: the last one is the decimal sign. The same sign twice: thousands. `'`, `’` and spaces of any kind separate thousands, only in groups of exactly three digits.
- One sign once, with exactly three digits after it, one to three before it, and not `0` before it: unclear. `value` reads it as thousands, `other` as decimals. With `point` given, it's clear.
- One sign once, otherwise: decimals, whatever `point` says.
- `-` or `−` right in front of the number, and not after a letter or digit, makes it negative.

- [ ] **Step 1: Write the failing test**

```python
@pytest.mark.parametrize(("text", "values"), [
    ("€49.00", ["49.00"]), ("49,00 €", ["49.00"]), ("$1,299.00", ["1299.00"]), ("1.299,00 €", ["1299.00"]),
    ("1 299,00 €", ["1299.00"]), ("1\u202f299 €", ["1299"]), ("CHF 1'299.–", ["1299"]), ("1,234,567", ["1234567"]),
    ("1.299,–", ["1299"]), ("0.999", ["0.999"]), ("12.5%", ["12.5"]), ("-5 °C", ["-5"]), ("−5", ["-5"]),
    ("10-20", ["10", "20"]), ("\u200e٤٩٫٥٠ ر.س", ["49.50"]), ("١٬٢٩٩", ["1299"]), ("3 for 10", ["3", "10"]),
    ("€49.00 €69.00", ["49.00", "69.00"]), ("14 January", ["14"]), ("Sold out", []), ("", []),
])
def test_numbers(text, values):
    assert [str(n.value) for n in numbers_in(text)] == values

@pytest.mark.parametrize(("text", "point", "value", "other"), [
    ("1.299", None, "1299", "1.299"), ("1,299", None, "1299", "1.299"),
    ("1.299", ".", "1.299", None), ("1.299", ",", "1299", None), ("999,00", ".", "999.00", None),
])
def test_unclear_numbers(text, point, value, other): ...

def test_a_clear_number_shows_the_sign(): # "$1,299.00" → ".", "49,00" → ",", "49" → None, "1.299" → None
def test_long_texts_take_no_time():       # 200,000 digits, and 200,000 times "1.": under a second each
```

- [ ] **Step 2: Run it and see it fail.** Run: `scripts/test.sh backend`. Expected: no module `app.checks.numbers`.
- [ ] **Step 3: Implement.** One regular expression for candidates, without nested repetition, then the rules above.
- [ ] **Step 4: Run it again.** Expected: all pass.
- [ ] **Step 5: Commit** with the message `Find numbers in a text, however they're written`.

---

### Task 2: What the browser sees

**Files:** `backend/app/pages/{js/page.js,reading.py,elements.py,preview.py,routes.py}`, `backend/app/ai/outline.py`, `testsite/testsite/app.py`, tests in `backend/tests/pages/{test_reading,test_elements,test_preview}.py`, `backend/tests/ai/test_outline.py`

**Interfaces:**
- Consumes: `numbers_in`.
- Produces:

```python
@dataclass(frozen=True)
class Lost:                              # what was there, to tell "gone" from "moved"
    tag: str
    text: str
    pictures: tuple[str, ...]
    around: tuple[str, ...]              # selectors of up to 5 parts around it, without body

class Target:   selector; exact; lost: Lost | None = None
class Reading:  text; box; seen: bool = True; pictures: tuple[str, ...] = (); unsure: bool = False; lost: Lost | None = None

async def read(page, targets, *, picture, wait=True, same: Callable[[Sequence[Reading]], bool] | None = None)
# `same` replaces `known`: whether everything is as last time. If not, it's confirmed as today

class Element:  selector; box; parent; text; tag
    kind: Literal["text", "list", "picture", "empty"]
    label: str                           # what describes a picture or an empty place, "" for the others
    number: dict | None                  # {"value": "1299", "other": "1.299" | None, "point": …}: a text of at most 40 characters with exactly one number
```

**Reading**

- `seen`: it's visible, and there's something to see: text, a picture, a video, an embedded frame, or a form field. An element that is there but empty or invisible gives `seen=False` and `text=""`.
- `pictures`: those that are visible and at least 24 px each way, or without a size because images weren't loaded: `img`, `video` with a poster, and elements with a background image. Each is named by the path of its address, without host and query. A `data:` address is named by a hash. The same name twice counts once.
- `lost` is filled for every exact target that was found.
- `unsure`, only for exact targets with `Target.lost` that aren't found exactly once. It's true if more than one element fits; if a visible element with the same tag and the same text (or, without text, the same first picture) is elsewhere; or if fewer than half of `around` still fit exactly one element. If `around` is empty, only the first two count.

**Choosing**

- `pickable` also gives pictures, with what's in `alt`, `aria-label`, `title` or a `figcaption` as the label, and `svg` and `canvas` from 24 px each way. And containers that have no text but at least one picture. And empty places from 24 px each way for which `hintOf` finds something.
- `list`: `ul`, `ol`, `table`, `tbody`, `dl`, or at least 3 children with the same tag and classes that are at least 60% of all children.
- `outline.py` leaves out elements without text, as it does with those that look like the part around them, so AI sees exactly what it saw before.
- **The picture of a preview** is up to `TALLEST_PREVIEW = 10_000` px. First the elements are listed, then the page is scrolled through in steps of 800 px with 100 ms each, for at most 10 seconds, and back up. Then `screenshot(full_page=True, clip=…, timeout=12_000)`; if that fails, today's way with 4,000 px. Then the boxes of the same elements are measured again, through a handle to them and not by their selectors: what appears while scrolling isn't there in a check, so it must not be offered.

- [ ] **Step 1: Write the failing tests**

```python
# test_reading.py
async def test_what_can_be_seen(...)            # text, only an img, only an svg, empty, display:none, opacity:0, an iframe, an input
async def test_pictures_are_known_by_their_path(...)   # /picture/a?sig=1 and ?sig=2 are the same, /picture/b isn't; 10 px icons don't count
@pytest.mark.parametrize(("then", "unsure"), [
    ("<main><p>a</p><p>b</p></main>", False),                              # the button is gone
    ("<main><p>a</p><button>New</button><button>Order</button><p>b</p></main>", True),   # moved
    ("<section>something else</section>", True),                          # everything was rebuilt
    ("<main><p>a</p><button>New</button><p>b</p></main>", False),          # another one is there instead
])
async def test_gone_or_moved(then, unsure, ...)  # before: <main><p>a</p><button>Order</button><p>b</p></main>, with ids on nothing

# test_elements.py
async def test_kinds(...)                       # a price, ul, three equal cards, a gallery without text, a figure with alt, <div class="slots" style="height:80px">
async def test_a_number_is_only_offered_when_there_is_one(...)   # "€49.00", "€49.00 €69.00", a long sentence with one number
# test_preview.py
async def test_a_tall_page_is_shown_to_10000_px_and_keeps_its_layout(...)   # 100vh banner stays 800 px
async def test_pictures_further_down_are_loaded(...)                        # loading=lazy, by the colour of a pixel at 9,000 px
async def test_what_only_appears_by_scrolling_is_not_offered(...)
async def test_if_the_tall_picture_fails_it_is_4000_px(...)                 # screenshot patched to fail once
# test_outline.py
def test_pictures_and_empty_elements_do_not_reach_ai()                      # same list as without them
```

- [ ] **Step 2: Run them and see them fail.** Run: `scripts/test.sh backend pages testsite`.
- [ ] **Step 3: Implement.** The API gives `elements` with the new fields as they are. The type in `frontend/src/lib/types.ts` follows in Task 5.
- [ ] **Step 4: Run them again.** Expected: all pass, with those of the solver, which read pages too: `scripts/test.sh backend pages testsite solver`.
- [ ] **Step 5: Commit** with the message `See pictures, lists and empty places, and tell gone from moved`.

---

### Task 3: Rules

**Files:** Create `backend/app/checks/rules.py`, a migration, `backend/tests/checks/test_rules.py`. Modify `backend/app/{watches/{models,schemas,service,routes},checks/{decide,run},changes/{models,describe,schemas,service}}.py`, `backend/tests/{checks/test_decide,watches/test_watches,pages/test_checks,changes/test_describe}.py`

**Interfaces:**
- Consumes: `numbers_in`, `Reading`, `Target`, `Lost`.
- Produces:

```python
RuleCode = Literal["changes", "contains", "lacks", "below", "above", "gone", "added", "word", "picture", "appears"]

class Area:  # new columns
    rule: str = "changes"
    wanted: str | None                   # the word, or the number as "45.5"
    point: str | None                    # how the page writes decimals, for below and above
    known: dict | None                   # JSONB. What the rule remembers, see below. None: never read
class ChangedText:  # new columns
    said: str | None                     # the sentence, if before → after doesn't say it
    decides: str = "ai"                  # ai (or always, without it), yes or no: the rule has decided
    reason: str | None                   # why not, for "no"
AreaIn / AreaOut:  rule, wanted, point   # AreaOut also `now: str | None`, what to show as its current state
LastChange.before: str | None            # None: there's nothing it could be compared with

@dataclass(frozen=True)
class Rule:     code: RuleCode; wanted: str | None; point: Point | None
@dataclass(frozen=True)
class Outcome:  decides: Literal["ai", "yes", "no"]; before: str; after: str; said: str | None = None; reason: str | None = None
@dataclass(frozen=True)
class Verdict:  outcome: Outcome | None; known: dict; look_again: bool
def judge(rule: Rule, name: str, text: str | None, known: dict | None, reading: Reading) -> Verdict
def now(rule: Rule, text: str | None, known: dict | None) -> str | None
```

**What each rule does.** "First" is a reading without `known`: it's remembered, and never told.

| Rule | Remembers | Tells |
|---|---|---|
| `changes` | – | As today, `ai` |
| `contains`, `lacks` | – (uses the text) | `yes` when the word wasn't in the last text and is in this one, or the other way round |
| `below`, `above` | `number`, `unreadable` | `yes` when the last number wasn't below and this one is. Another number: `no`, with the reason. No number, or several, and `unreadable` not set: `yes` once, `unreadable` is set, `number` stays |
| `gone` | `seen`, `lost` (as in `Lost`) | `yes` when `seen` differs. `before` and `after` are the texts |
| `added` | `lines` | `ai` for lines that aren't in `lines`. `before` is `""`, `after` the new lines |
| `word` | `lines` | `yes` for such lines with the word |
| `picture` | `pictures` | `yes` for a new one, unless all are new and there are as many as before |
| `appears` | `pictures` (uses the text) | `ai` for lines that weren't in the last text, `yes` for a new picture as in `picture` |

- Words compare without case, accents and Arabic vowel signs, and with single spaces, as `plain` in `picking.ts` does.
- `lines`: 16 hex digits of a hash for each line, the ones seen last at the end, at most 5,000. Lines that are there now are always kept. If the text was too long and had to be cut, its last line doesn't count.
- `look_again` when a text has become empty, a number is lost, or something is no longer seen, as today for a text that's gone.
- **Not found:** for `gone`, `unsure` or an exact target that was never read is the problem "Can't find". Otherwise `seen` is false. For the other rules it's the problem, unless `may_disappear` is on. Then the text is `""`, and `below` and `above` wait without a word.
- **Sentences** (`said`): "{name}: €49.00 → €44.90, below 45", "{name} has no number any more: “Sold out”", "{name} is gone", "{name} is back", "{name}: “Sale” is there now", "{name}: “Out of stock” isn't there any more", "New in {name}: “…”" and with more lines "3 new in {name}: “…”" with the first one, "A picture appeared in {name}", "2 pictures appeared in {name}". Reasons: "€48.00 isn't below 45", "€44.00 was below 45 already", and the same for above.
- In a change, the texts with `yes` come first, then `ai`, then `no`. `describe` uses `said` if there is one, and the first text leads.
- `now`: for `gone` "There" or "Not there", with the text after it if there is one: "There: Order now". Otherwise the text, and "2 pictures" if there's no text but pictures.
- A watch with the rule `picture` always loads in the browser. For the others, `_compare_ways` also compares `seen` and `pictures`.
- `_set_areas` resets `text`, `told` and `known` when `selector`, `exact`, `rule`, `wanted` or `point` changes. A new address or login resets `known` too.
- 422 `word_missing` "Say which word." for `contains`, `lacks` and `word` without one, `number_missing` "Say which number." for `below` and `above`. `wanted` has at most 100 characters, and is dropped for the rules that don't use it.

- [ ] **Step 1: Write the failing tests**

```python
# test_rules.py: a helper `story(rule, *readings)` gives what is told after each reading
def test_below_45():        # 50, 44, 43, 46, 44 → -, yes, no "€43.00 was below 45 already", no "€46.00 isn't below 45", yes
def test_a_price_that_is_sold_out_for_a_while():   # 50, "Sold out", "Sold out!", 44 → -, yes, -, yes
def test_a_price_next_to_the_old_one():            # "€49.00" then "€39.00 €49.00" → told once as "no number"
def test_the_same_number_in_other_words():         # "€49.00" → "€49.00 incl. VAT" → nothing
def test_words_cross():     # contains "sale": "x", "Big SALE", "Sale 2", "x", "sale" → -, yes, -, -, yes. lacks: the reverse
def test_new_entries():     # added: a b / c a b / a b / c a b / b a → -, "c", -, -, -
def test_half_a_list():     # 20 entries, then 10, then 20 → nothing
def test_the_word_in_each_new_entry():             # word "balcony": two entries with it at two checks → both told
def test_pictures(): ...    # one more, one instead of one of two, all with new addresses, one instead of the only one
def test_empty_place():     # "", "Slot", "", "Slot" → -, "Slot", -, "Slot"; "Monday" → "Monday\nTuesday" → "Tuesday"
def test_gone_and_back(): ...                      # with a text, and with only a picture
@pytest.mark.parametrize("rule", ALL_RULES)
def test_the_first_reading_is_no_news(rule): ...   # nor is the second, if it's the same
@pytest.mark.parametrize("rule", ALL_RULES)
def test_not_found(rule): ...                      # a problem; with may_disappear none; for gone only when unsure
def test_the_memory_of_a_list_has_an_end():        # 6,000 lines at once are all kept, then the oldest go

# test_checks.py, with the real browser
async def test_each_rule_from_page_to_change(...)  # one story per rule, side by side
async def test_a_list_that_loads_half_once(...)    # nothing, and the next full one neither
async def test_moved_is_a_problem_and_gone_is_a_change(...)
async def test_an_edit_during_a_check_starts_the_part_over(...)   # the old memory isn't saved
async def test_existing_watches_go_on(...)         # rows as the last migration left them: same texts, no change, then one
# test_watches.py
async def test_only_the_part_that_is_told_for_something_else_starts_over(...)
async def test_a_copy_has_the_same_rules(...)
async def test_a_rule_without_its_word_or_number(...)
```

- [ ] **Step 2: Run them and see them fail.** Run: `scripts/test.sh backend pages`.
- [ ] **Step 3: Implement.** The migration has `server_default` for `rule` and `decides`, so that existing rows need nothing.
- [ ] **Step 4: Run them again,** and `alembic check`. Expected: all pass, no differences.
- [ ] **Step 5: Commit** with the message `Tell about a part only when its rule says so`.

---

### Task 4: Who decides

**Files:** `backend/app/{ai/{jobs,outline},changes/{service,routes,schemas},pages/routes}.py`, `frontend/src/lib/types.ts`, `frontend/src/app/(app)/(changes)/{changes-pane,changes/ignored/page,changes/[id]/{page,ai-decision}}.tsx`, `frontend/src/app/(app)/watches/{watch-item,[id]/page}.tsx`, tests in `backend/tests/{ai,changes}`, `e2e/tests/{changes,ai}.spec.ts`

**Interfaces:**
- Consumes: `ChangedText.{decides, reason, said}`.
- Produces: `ChangeListed.decided_by: Literal["ai", "rule"] | None`, `SuggestedArea.rule: RuleCode`.

**Rules**

- `judge_or_alert`: any `yes` → alert at once, AI isn't asked, `verdict` stays `none`. Only `no` → `verdict = "ignored"`, `reason` of the first text, read already, no alert. Otherwise as today, and AI gets only the texts with `ai`. If it fails, the change alerts.
- `decided_by`: `ai` if there's a `model_name`, `rule` if a text says `yes` or `no` and AI wasn't asked, else none. Only AI's decisions can be corrected, and only their `ai` texts become examples.
- **Ignored changes:** the home screen says "4 changes ignored this week". The list is called "Ignored changes". Each says why, as today. In the history of a watch: ", ignored".
- **The page of a change** that a rule ignored: "You weren't told, because €48.00 isn't below 45." and the link "Change when I'm told" to the watch's edit form. It has no "Should have told me".
- **The list of watches** says "Changed at 10:42", without "was …", when `last_change.before` is `None`.
- **AI's suggestions:** `chosen` gives `rule`: `appears` for an empty place, `added` for an element of the kind `list`, else `changes`.

- [ ] **Step 1: Write the failing tests**

```python
async def test_parts_that_disagree(...)   # yes+no, yes+ai, no+ai with AI saying no, yes, and failing, no+no: verdict, alert or not, sentence, questions asked
async def test_ai_only_sees_what_it_decides(...)
async def test_a_rule_can_not_be_corrected(...)          # 409, and it's no example later
async def test_what_ai_suggests_has_the_fitting_rule(...)
```

```ts
test("a price above the limit is on the ignored list, with the reason and a way to change it")   // changes.spec.ts
```

- [ ] **Step 2: Run them and see them fail.** Run: `scripts/test.sh backend e2e_changes`.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `scripts/test.sh backend frontend e2e_changes e2e_ai`. Expected: all pass.
- [ ] **Step 5: Commit** with the message `Let rules decide by themselves, and ask AI only about the rest`.

---

### Task 5: The screen

**Files:** Create `frontend/src/lib/rules.ts`, `rules.test.ts`, `frontend/src/components/chooser/*`, `e2e/tests/choosing.spec.ts`. Modify `frontend/src/{lib/{picking,types}.ts,components/watch-form.tsx}`, `frontend/src/app/(app)/watches/[id]/page.tsx`, `e2e/{playwright.config.ts,tests/{testsite,screens,watching.spec,watches.spec,ai.spec,logins.spec,cloudflare.spec,every-screen.spec}.ts}`. Remove `frontend/src/components/picker/`

**Interfaces:**
- Consumes: the new fields of `PageElement`, `Area` and `SuggestedArea`.
- Produces:

```ts
export type Rule = { rule: RuleCode; wanted: string | null; point: "." | "," | null };
export type Kind = "text" | "number" | "list" | "picture" | "empty" | "page";
export const kindOf = (element: PageElement | null): Kind          // null: the whole page
export const choicesFor = (kind: Kind | null): RuleCode[]           // null, for a typed selector: all of them
export const wordsFor = (code: RuleCode, kind: Kind | null): string // "the text changes", "it falls below"
export const sentence = (rule: Rule): string                        // "it falls below 45"
export const alreadyTrue = (rule: Rule, element: PageElement): boolean
export function likely(elements: PageElement[]): number[]           // picking.ts, at most 30

<Chooser open preview areas replace onAdd(area) onChange(key, rule) onRemove(key) onClose />
```

**Choices,** in this order, the first is chosen at the start:

| Kind | Choices |
|---|---|
| text | the text changes · it contains … · it no longer contains … · it disappears or comes back |
| number | the number changes · it falls below … · it rises above … · it disappears or comes back |
| picture | it disappears or comes back |
| list, page | something new is added · anything in it changes · a word appears in it … · a picture appears in it |
| empty | something appears in it |

**The chooser**

- A `<dialog>` with `showModal()` that fills the window, titled "Choose what to watch" (`h1`), with the address and **Done**. Escape and the phone's back button close it, as Done does. The focus goes back to the button that opened it. What is behind it can't be reached meanwhile.
- **When it opens:** by itself when "Load page" is done and AI wasn't asked, or found nothing. With "Choose parts" on the form, which loads the page first if it isn't there, or "Choose myself" after AI has found something. With "Pick it again": it then says "Tap on “Price” to pick it again.", and closes after the choice, keeping the part's name and rule.
- **From 700 px wide** the picture is left and the panel right, 20rem wide, each scrolling by itself. **Below,** the panel is a sheet of at most 60% of the height, with a button "Show the page" / "Show the choices" that folds it to one line. Selecting something unfolds it. In windows lower than 480 px, the panel is on the right from 600 px on.
- **The picture:** as today, with zoom. Also an outline that follows the mouse, a thin outline around likely parts, and one around what's being watched. Likely are numbers, pictures from 80 px, `h1` to `h3` and lists, outside of `nav` and `footer`, the first 30 of the page. All outlines are only decoration for screen readers.
- **The panel** from top to bottom: what is selected ("Number" and "€49.00"; the label for a picture, or "A picture without a description"), Smaller and Larger, **Tell me when** as radio buttons with the field next to the choice that needs one, **Add**; **Whole page**; **Find on the page**; **Watching 2** with each part's name, sentence, **Change** and **Remove**. Nothing selected: "Tap on what you want to watch."
- **Numbers:** "Read as 1,299.00", in the user's way of writing. If there's `other`, a button "It's 1.299" switches, and back. `point` is saved from the switch, or from what the number shows.
- **Already true:** "That's the case already. You'll hear when it happens again."
- **"It no longer contains"** turns "May disappear" on. It can be turned off on the form.
- **Change** selects the part on the picture again, if it's there, with its choice, and Add becomes **Save**. The same part with the same choice can't be added twice; the button is then disabled and says "Already watching".
- **Find on the page** also finds the labels of pictures and empty places. An empty search field shows the likely parts as a list, so that everything works without the picture.

**The form**

- The picker is gone from it. Each part has its name, its text, a select "Tell me when" with its field, "May disappear", and Remove. "May disappear" isn't shown for "it disappears or comes back".
- A typed selector gets all choices. For `below` and `above`, `point` stays empty.
- "Tell me when" for the wish becomes **"What matters to you, in your own words"**, with the hint: "AI uses this for parts where you want to hear about changes or new entries. Leave it empty to hear about all of them."
- The watch's page shows each part's sentence under its name, "Tells you when it falls below 45", and the wish as "What matters to you: …".

- [ ] **Step 1: Write the failing tests**

```ts
// rules.test.ts, picking.test.ts
test("each kind offers its choices, in order"); test("what is already true"); test("sentences");
test("likely parts are at most 30 and leave out menus"); test("finds pictures by their description");
// choosing.spec.ts
test("a price below 45, chosen by touch at 280 px")          // Load page → opens by itself → tap → falls below 45 → Add → Done → Start watching → alert
test("the same with only the keyboard")                      // through "Find on the page"
test("a picture, a list, an empty place and the whole page offer what fits")
test("a number that can be read in two ways")
test("nothing on the form is lost by opening and closing")   // Done, Escape, back; name, tags, open "More options"
test("the same part for two things, changed and removed")
test("a part that can't be found is picked again, and keeps its rule")
test("folding, unfolding and turning the phone keep the selection")
test("the chooser is right at every size, in light and dark, with large text, folded and unfolded")
```

`checkScreen` looks only inside of `dialog:modal` if one is open. Existing tests change "Watch this" to "Add", "Find text on the page" to "Find on the page", and press Done.

- [ ] **Step 2: Run them and see them fail.** Run: `scripts/test.sh frontend e2e_watching`.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `scripts/test.sh frontend e2e_watching e2e_watches e2e_ai e2e_screens e2e_logins e2e_cloudflare`. Expected: all pass. Look at screenshots of the chooser at 280, 720 and 1280 px, in light and dark, and compare them with layout A in `docs/design/selector.html`.
- [ ] **Step 5: Commit** with the message `Choose what to watch on a screen of its own`.

---

### Task 6: Prove it

**Files:** `docs/PRD.md` (4.3, 4.4, 4.6, 4.7, 8, 9), `README.md`, `docs/checklist.md`, `docs/findings/milestone-9.md`

- [ ] **Step 1: An update of a real installation.** With an installation made from `develop`: a watch with AI's areas, one with "May disappear", one with a login, each with a change. Update it to this branch. Expected: the next checks tell nothing new, a real change is told as before, and `make backup` and `make restore` still work.
- [ ] **Step 2: Try the design's tests 1, 2, 9, 11 and 12** (section 9) against the running app in the way a user would, as far as they're about this milestone, and write down what happened.
- [ ] **Step 3: Update the documents.** The PRD gets the rules and the milestones 9 to 11. The checklist gets "Choose parts of a real shop, a list and a page with pictures". The findings say what the trials showed, and that change pictures still stretch `100vh` banners, which milestone 11 has to solve.
- [ ] **Step 4: Run everything.** Run: `make lint` and `make test`. Expected: all 17 groups pass.
- [ ] **Step 5: Commit** with the message `Milestone 9: prove it, and say what changed`.

---

## After the last task

A fresh reviewer reads the whole branch, with the Review Focus above. Then the product owner decides about merging.
