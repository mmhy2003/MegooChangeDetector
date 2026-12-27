# Milestone 10: Get the page ready Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The user closes popups, taps, scrolls and hides parts on the page they're setting up, and the app does the same before every check.

**Architecture:** While the user gets a page ready, the checker keeps it open. Each action is a request that the checker answers with a new picture and list of the page, in the same preview that "Choose" uses. What was done is written down as steps. One module finds and does a step, for the open page and for checks alike.

**Tech Stack:** As in milestone 9. No new packages.

**Spec:** `docs/superpowers/specs/2026-12-27-choose-what-to-watch-design.md` (sections 3, 4, 7, 8 "Get it ready", 9)

## Global Constraints

- The Global Constraints of the earlier plans still apply. No real sites, no local models, and nothing is pushed unless the product owner says so.
- **If the app isn't sure, it doesn't tap.**
- **A failed step is a problem and never a change.** A popup that doesn't show up is neither.
- **A tap that the user was asked about is done at most once in a check,** also after a crash.
- At most 20 steps. All waiting for "if it's there" together takes at most 5 seconds. Scrolling takes at most 15. A check with steps has 150 seconds, and 240 with a login.
- The open page closes after 5 minutes without an action. There's one at a time.
- Existing watches have no steps and behave exactly as before, also in how fast they are.
- Nothing the user taps on is written to a log.
- Every screen: no sideways scrolling, 44 px targets, WCAG AA, usable by keyboard and screen reader, at 280 to 1280 px, in light and dark.
- **Not in this milestone:** typing, dropdowns, comparing pictures, boxes.

## What the trials showed

Tried on 28 December 2026 with the app's own browser and pages of the test site.

| Question | Result |
|---|---|
| A tap, then a new list and picture of the whole page | 1 to 1.5 seconds on a normal page, 1.5 to 3 with 10,000 px and 150 images |
| The picture while a popup is open that also locks scrolling | The whole page is there, with the popup where it stands in the window |
| Finding what's under a finger inside a web component, and in a frame from another site | Works, and tapping it does too |
| Tapping on a button that a popup covers | Refused by the browser after the time limit. So a wrong tap through a popup can't happen |
| Hiding with a style sheet made by a script, on a page that forbids styles | Works, also in the quick way |
| How much of the window something in front covers, at 40 points | Popup with a dark background 40, cookie bar 8, header 0, a page that is itself one big fixed box 0 |
| Frames in the list of what can be chosen | **They're missing,** so an advert or popup in a frame couldn't be hidden |

## Where this differs from the design

| Design | This plan | Why |
|---|---|---|
| "Get it ready" shows a live page, built on the login browser | The page stays open, but the screen shows a picture that is renewed after each action | The user sees the whole page, with the same zoom and gestures as in Choose, and it works on a slow connection. A phone that is locked for a minute loses nothing. Building it is much simpler. The price: no moving pictures, and 1 to 3 seconds for each tap |
| Asked-about taps are done once in a check, and the second look is left to the next check | If the next check finds the same, it's believed. Without that, "gone" would never be told | A check without a second look would always have its doubts |
| Hiding starts at once, whenever a part turns up | Parts are hidden after loading, after each step, and again right before each reading and picture | A page can't be trusted to keep a style from the start |

## Review Focus

1. **A popup that varies:** another text on the button, a new wrapper around it, in a frame today and in the page tomorrow, or two popups in a row. It's closed or left alone, never mistaken. (Task 1)
2. **A popup that comes while the steps are being done,** and covers what has to be tapped next. (Task 1)
3. **The checker, the browser or the phone stops while the page is open.** The user can go on or start again, a renewed session isn't lost, and checks of that login go on. (Task 3)
4. **A step that leads somewhere else:** to another address, a new window, a sign-in page, a download, or a page that never finishes loading. (Tasks 1, 3)
5. **Steps that were changed on the form but not saved, or saved while a check runs.** The old texts must never meet the new steps. (Tasks 2, 4)

## File Structure

```
backend/app/pages/steps.py               what a step is, and doing it
backend/app/pages/ready.py               the page that stays open: job "ready"
backend/app/pages/js/page.js             also: what's at a place, finding a tap again, hiding, what's in front
backend/app/pages/preview.py             looks at the page after its steps
frontend/src/components/chooser/
  ready-panel.tsx                        steps, scroll, hide, questions
  use-preview.ts                         also: the open page and its actions
frontend/src/lib/steps.ts                a step in words
testsite/testsite/popups.py              /popups/{name}: late, sometimes, in a frame, in a web component
e2e/tests/ready.spec.ts                  a group of its own, "e2e_ready"
```

---

### Task 1: Doing a step

**Files:** Create `backend/app/pages/steps.py`, `testsite/testsite/popups.py`, `backend/tests/pages/test_steps.py`. Modify `backend/app/pages/{js/page.js,elements,reading,loading}.py`, `testsite/testsite/app.py`, `backend/tests/pages/test_elements.py`

**Interfaces:**
- Produces:

```python
class Hop(BaseModel):    selector: str; into: Literal["frame", "shadow"] | None = None    # the last one leads to the element
class Tap(BaseModel):    do: Literal["tap"]; path: list[Hop]; tag: str; words: str; label: str; needed: bool; careful: bool = False
class Scroll(BaseModel): do: Literal["scroll"]
class Hide(BaseModel):   do: Literal["hide"]; selector: str; tag: str; id: str; classes: list[str]; words: str
Step = Annotated[Tap | Scroll | Hide, Field(discriminator="do")]          # words and label: at most 100 characters

@dataclass
class Prepared:
    used: set[int]                       # which taps and hidden parts were there
    done: set[int]                       # careful taps that were done. Never again in this check

async def prepare(page: Page, steps: Sequence[Step], prepared: Prepared) -> None      # raises PageError("step_failed", words)
async def finish(page: Page, steps: Sequence[Step], prepared: Prepared) -> None       # right before reading: late popups, and hiding
async def at(page: Page, x: float, y: float) -> Tap | NoTap                           # x, y on the whole page. NoTap.reason: typing, unreachable, nothing
async def tap(page: Page, step: Tap, wait: float) -> bool                             # False: it isn't there
def is_risky(step: Tap, sends_form: bool) -> bool
```

**Finding a tap again**

- **At a place:** for `y` below the window's first 800 px, the page is scrolled so that the place is in the middle, and what is fixed to the window is looked through. Frames and open web components are entered. The step is about the nearest `a`, `button`, `summary`, `label`, checkbox, radio button, `[role=button|link|tab|menuitem|checkbox|switch]` or `[onclick]` around it, or else the element itself.
- `path` uses `selectorFor`, which now takes the document or web component it works in.
- **Before each tap,** the element at `path` has to have the same tag and the same words. Without words, the same `label`. Words are compared without case, accents and numbers, so that "Show more (12)" stays the same.
- **If it doesn't fit,** the only visible element with the same tag and words, first in the same document or component, then in the whole page with its frames. If there are several, or it has no words and no label, it isn't there.
- **Tapped** with the browser's own `click`, for at most 2 seconds. It refuses what is covered. Then the late popups are looked for once, and it's tried once more.
- After each tap, the page may calm down: the network is quiet, at most 3 seconds.

**Doing the steps**

- In order. `needed`: waits up to 10 seconds, then `PageError("step_failed")` with the words. Not `needed`: waits as long as there's something left of the 5 seconds, and goes on.
- `finish` looks once more for each tap that isn't `needed` and wasn't used, without waiting.
- **Scroll:** the window, or if that can't scroll, the largest thing in it that can. Down by one height at a time, until the height hasn't changed for 1.5 seconds, at most 15 seconds, and back up.
- **Hide:** an element fits if the tag is the same, and the `id` or at least half of the classes. If it has neither, the selector alone decides. It gets the attribute `data-megoo-hidden`, and a style sheet made by a script gives that `visibility: hidden`. **Something that contains a watched part, or is one, is never hidden,** for which `read` gets the steps too.
- **A page without scripts** (the quick way, or FlareSolverr's page): `needed` taps fail with `step_failed`, others and scrolling are skipped, hiding works. `loading.runs_scripts(page)` says which it is.
- `is_risky`: it sends a form with `method=post`, or its words contain one for buying, ordering, paying, sending, deleting, cancelling or subscribing, in English, Arabic, German, French or Spanish. Whole words only: "order" but not "border", and not "sort order". Accepting cookies is never risky.

**Choosing**

- `Element.front: bool`: it's in something fixed that lies in front, and isn't the page itself (more than half of the text). `Element.kind` gets `"frame"`: an embedded frame, or a web component that says nothing by itself, from 24 px each way, with `title` or `aria-label` as the label.
- `covered(page) -> bool`: at least 25% of 40 points of the window are covered like that.
- `tappable(page) -> list[{words, x, y, front}]`: up to 60 things to tap, also in frames and components, those in front first. For keyboards, screen readers and small screens.

- [ ] **Step 1: Write the failing tests**

```python
# test_steps.py, each records with `at` on one version of a page and replays on another
@pytest.mark.parametrize("kind", ["plain", "component", "frame", "frame from another site", "component in a frame"])
async def test_a_popup_is_closed_again(kind)
@pytest.mark.parametrize(("then", "tapped"), [
    ("the same", True), ("moved, same words", True), ("Accept all (3)", True), ("another wrapper", True),
    ("Order now at the same place", False), ("two with the same words", False), ("gone", False), ("covered by another popup", False),
])
async def test_only_the_right_one_is_tapped(then, tapped)          # what was tapped is counted by the page itself
async def test_a_popup_that_comes_late_and_covers_the_next_step()  # after 3 seconds, over "Show more"
async def test_what_is_not_there_costs_5_seconds_at_most()         # three of them
async def test_a_needed_step_that_fails_names_its_words()
async def test_scrolling()                                         # a list in three parts, an endless one, one inside a box
async def test_hidden_parts()                                      # late ones, a strict policy, quickly, one with other classes, one around a watched part
async def test_places_far_down_and_behind_a_fixed_header()
async def test_fields_say_that_typing_is_not_possible()            # input, textarea, select, contenteditable
def test_risky_words()                                             # 5 languages: "Order now", "اشترِ الآن". Not: "Border", "Sort order", "Accept all"
async def test_careful_taps_are_not_repeated()                     # prepare twice with the same Prepared
async def test_a_page_without_scripts()
# test_elements.py
async def test_what_lies_in_front_and_what_covers_the_page()       # the five pages of the trial
async def test_frames_can_be_chosen()
```

- [ ] **Step 2: Run them and see them fail.** Run: `scripts/test.sh pages testsite`.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `scripts/test.sh backend pages testsite`. Expected: all pass.
- [ ] **Step 5: Commit** with the message `Do what the user did on a page, if it's certain`.

---

### Task 2: Steps before every check

**Files:** `backend/app/{watches/{models,schemas,service,routes},checks/{run,decide,problems},pages/{models,preview,routes}}.py`, a migration, `testsite`, tests in `backend/tests/{watches/test_watches,pages/{test_checks,test_checks_with_login,test_preview}}.py`

**Interfaces:**
- Consumes: `Step`, `prepare`, `finish`, `Prepared`, `covered`, `tappable`.
- Produces:

```python
class Watch:    steps: list[dict]                 # JSONB, []
                steps_used: dict[str, str]        # place of the step -> when it was last needed
                doubtful: bool = False            # the last check couldn't look twice
class Preview:  steps: list[dict]; step_problem: str | None; covered: bool; tappable: list[dict]
WatchIn / WatchChange / WatchOut:  steps          # at most 20: 422 "too_many_steps". WatchOut also steps_used
POST /previews {url, login_id, steps}
PROBLEMS["step_failed"] = ("Can't tap “{detail}”", "The page has changed. Get it ready again.")
```

**Rules**

- A watch with a tap or a scroll always loads in the browser. Hiding alone doesn't change how it loads.
- `prepare` and `finish` run inside of what `visit` and `open` call, before `read`. With a login, whether the page is the test page is decided by where the steps have led.
- **`step_failed`** loads the page once more, as a missing part does. Then it's the problem, and alerts like others after three checks.
- **With careful taps:** nothing that loads the page a second time does it once such a tap was done: a missing part, a step that failed later, comparing the two ways, a login that looks signed out, or a browser that stopped. If `job.tries > 1`, the check isn't done at all, and waits for its next time.
- **Doubt:** when such a check would have looked again, nothing is told or saved except `doubtful`. If the next check has the same doubt, it's believed.
- `steps_used` is saved with each good check.
- **Changing the steps** starts every part over, drops the picture, and raises `version`, as a new address does. A duplicate has the same steps.
- A preview does the steps before it looks. If one fails, the preview is ready all the same, with `step_problem`, and shows the page as it is.

- [ ] **Step 1: Write the failing tests**

```python
# test_checks.py
async def test_a_popup_never_causes_a_change(…)              # late, only every second visit, in a frame, in a component; 4 checks each
async def test_a_list_behind_show_more(…)                    # and "Show more" gone: a problem, no change, then solved
async def test_an_advert_that_is_hidden(…)                   # another one at each visit, also in the quick way
async def test_a_careful_tap_happens_once(…)                 # with a missing part, a failing later step, and a checker that died. Counted by the site
async def test_a_doubt_is_believed_the_second_time(…)
async def test_steps_on_a_page_behind_a_login(…)             # with a renewing session, and steps that lead away from the test page
async def test_the_time_limit(…)                             # 20 steps that are not there, with a login
async def test_watches_without_steps_do_not_get_slower(…)    # the same visits as before, counted by the site
# test_watches.py
async def test_other_steps_start_every_part_over(…)          # but the same steps sent again don't
async def test_steps_that_make_no_sense_are_refused(…)       # 21, an unknown kind, a path without an end
# test_preview.py
async def test_a_preview_after_its_steps(…)                  # and with one that fails; covered; what can be tapped
```

- [ ] **Step 2: Run them and see them fail.** Run: `scripts/test.sh backend pages`.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run them again,** with `solver`, and `alembic check`. Expected: all pass, no differences.
- [ ] **Step 5: Commit** with the message `Get the page ready before every check`.

---

### Task 3: A page that stays open

**Files:** Create `backend/app/pages/ready.py`, `backend/tests/pages/test_ready.py`. Modify `backend/app/{jobs/queue,checker}.py`, `backend/app/pages/{models,routes,preview}.py`, the migration of task 2, `backend/tests/pages/test_checks_with_login.py`

**Interfaces:**
- Consumes: everything from tasks 1 and 2.
- Produces:

```python
queue.READY = ("ready",)                         # a lane of its own, for one
class Preview:  live: str | None                 # opening, open, or None
                asked: dict | None; number: int  # the last action and its number
                answered: int                    # the last one that was done
                note: str | None                 # why nothing happened
                question: dict | None            # {"about": "risky" | "other_page", "words" or "url", "step"}

POST   /previews/{id}/live       202             # opens it. Another one that is open closes
DELETE /previews/{id}/live       204
POST   /previews/{id}/actions    202             # 409 "busy" while one is being done, 409 "closed" if it isn't open
class Action(BaseModel):
    do: Literal["tap", "hide", "scroll", "remove", "answer"]
    x, y: float | None; selector: str | None; index: int | None; yes: bool | None
PATCH  /previews/{id}/steps/{index}  {needed}    204     # no need for the page
PreviewOut:  steps, step_problem, covered, tappable, live, busy, note, question
```

**Rules**

- The job opens the page like a check does, does the steps, and waits for actions: it looks into the database every 0.3 seconds. After each action it looks at the page as a preview does, saves that in the same row, and tells the screen (`tell(db, "preview", id)`).
- **Tap:** finds out what's there. `NoTap` gives a note: "Typing isn't possible here yet.", "This can't be repeated. Hide it instead.", "There's nothing to tap." A risky one asks first, and isn't tapped before the answer: "This would be done again at every check. Keep this step?" Then it's `careful`.
- `needed` is proposed: off if it was in front (`Element.front`), or if something in front is gone after it. Else on.
- **Another address** after a tap (not only another `#`), or a new window: asks "This leads to another page. Watch that page instead?" Yes: `url` of the preview is that address, and there are no steps. No: the step stays, and for a new window it's closed and the step dropped.
- **Hide** by the selector of an element in the list. **Remove** loads the page again and does the steps that are left.
- The 21st step: a note, "That's as many steps as a page can have."
- **With a login:** the job has the login's group, so its checks wait. What the site renews is saved after every action. If it turns out to be signed out, the page closes with that problem.
- **The end:** the row's `live` becomes `None` on `DELETE`, after 300 seconds without an action, when the browser stops, and when another one is opened. The picture and list stay, so choosing goes on. A checker that dies: the job is taken again after 2 minutes and ends, and `POST live` also starts over at once.
- Popups, questions from the page and downloads: the browser answers No, as in a check.
- FlareSolverr's page, which has no scripts: opens, with the note "Taps and scrolling don't work on this site. Hiding does."

- [ ] **Step 1: Write the failing tests**

```python
async def test_close_a_popup_then_show_more_then_hide(…)       # three steps in order, picture and list renewed each time
async def test_what_it_asks(…)                                 # risky: yes and no; another address: yes and no; a new window: yes and no
async def test_removing_a_step_does_the_others_again(…)
async def test_one_action_at_a_time_and_one_page_at_a_time(…)
async def test_it_closes(…)                                    # DELETE, after 5 minutes, the browser stops, the checker dies, another is opened
async def test_with_a_login(…)                                 # renewed twice, a check waits and works afterwards, signed out meanwhile
async def test_a_page_that_never_finishes_loading_after_a_tap(…)
async def test_nothing_that_was_tapped_is_in_a_log(…)
async def test_strangers_can_not_use_it(…)                     # every new route without a sign-in: 401
```

- [ ] **Step 2: Run them and see them fail.** Run: `scripts/test.sh backend pages`.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run them again.** Expected: all pass.
- [ ] **Step 5: Commit** with the message `Keep a page open while the user gets it ready`.

---

### Task 4: The screen

**Files:** Create `frontend/src/components/chooser/ready-panel.tsx`, `frontend/src/lib/{steps,steps.test}.ts`, `e2e/tests/ready.spec.ts`. Modify `frontend/src/components/{chooser/{chooser,panel,page-picture,use-preview},watch-form}.tsx`, `frontend/src/lib/{types,picking,rules}.ts`, `frontend/src/app/(app)/watches/[id]/{page,edit/page}.tsx`, `scripts/test.sh`, `e2e/playwright.config.ts`

**Interfaces:**
- Consumes: the API of tasks 2 and 3.
- Produces:

```ts
export type Step = { do: "tap" | "scroll" | "hide"; words: string; needed?: boolean; careful?: boolean } & Record<string, unknown>;  // kept as it came
export const stepSentence = (step: Step): string;   // Tap “No thanks” · Tap a button without a name · Scroll to the end · Hide “10% off” · Hide a part without text
usePreview(...) also gives: open(), close(), act(action), setNeeded(index, needed)
```

**The switch**

- At the top of the chooser: **Get it ready** and **Choose**, as radio buttons that look like a switch. It starts in Choose. It starts in Get it ready if `covered` or `step_problem`, or with "Get it ready again" from the watch's page. Then it says "Something is in the way. Close it first." or "Can't tap “Show more”. Do it again, or remove the step."
- Going to Get it ready opens the page: "Opening the page…". What was selected in Choose stays selected.

**Get it ready**

- The same picture, zoom and gestures. A tap shows a ring at the place and "Tapping…" until the new picture is there. Meanwhile nothing else can be tapped. After 10 seconds: "This takes longer than usual."
- **The panel:** the note or question, if there is one, with its buttons; "Before every check" with the steps in order, each with **Remove**, and for taps the choice "if it's there" / "has to be there"; **Scroll to the end**, **Hide a part**; "What can be tapped", a list with a search field, for everybody who can't or doesn't want to use the picture; and **Choose what to watch**, which leads to Choose.
- Nothing yet: "Use the page as you normally would. The app does the same before every check."
- **Hide a part:** then a tap selects, with Smaller and Larger as in Choose, and **Hide this** does it. What lies in front is selected first: `smallestAt` prefers elements with `front`, in both modes.
- **With a login,** the first tap asks: "You're signed in here. What you tap on really happens, now and at every check." **Go on** or **Cancel**.
- Always there, small: "The app asks before risky taps, but it can't recognise every one."
- If the page has closed: "The page was closed after 5 minutes. **Open it again**". If it was opened elsewhere: "This page was opened somewhere else."
- Notes, questions and new steps are announced to screen readers. The focus goes to a question's first button, and back to the picture or list afterwards.

**The form and the watch's page**

- The form shows "Before every check" with the sentences, if there are steps, and "Choose parts" leads to both. Steps are only sent when saving. If they differ from the saved ones: "All parts start over, without an alert."
- With a tap or a scroll, the form says that the page is always loaded in the browser, as in milestone 9.
- A new address on the form drops the steps. "Watch that page instead" changes the address on the form.
- The watch's page lists the steps, with "last needed 3 January" for those that aren't always there. The problem `step_failed` has the button **Get it ready again**.
- An embedded frame can be chosen for "it disappears or comes back".

- [ ] **Step 1: Write the failing tests**

```ts
// steps.test.ts, picking.test.ts
test("sentences"); test("what lies in front is found first");
// ready.spec.ts
test("a popup, a cookie bar in a component and Show more, by touch at 280 px")   // starts in Get it ready; then choose, save, and three checks without a change
test("the same with only the keyboard")
test("hide an advert, larger and smaller, and remove it again")
test("a risky tap asks, and a tap that leads elsewhere too")
test("signed in: it warns once, and the session still works afterwards")
test("a step that fails leads from the watch's page back to getting ready")
test("the page closes by itself, a locked phone comes back, another window takes over")
test("going back and forth between the two keeps what was selected")
test("both sides are right at every size, in light and dark, with large text")
```

- [ ] **Step 2: Run them and see them fail.** Run: `scripts/test.sh frontend e2e_ready`.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `scripts/test.sh frontend e2e_ready e2e_watching e2e_watches e2e_ai e2e_logins`. Expected: all pass. Look at screenshots at 280, 720 and 1280 px, in light and dark, and compare them with `docs/design/selector-ready.html`.
- [ ] **Step 5: Commit** with the message `Get a page ready on the same screen as choosing`.

---

### Task 5: Prove it

**Files:** `docs/PRD.md` (4.3, 4.4, 8, "Not in version 1"), `README.md`, `docs/checklist.md`, `docs/findings/milestone-10.md`, `docs/superpowers/specs/2026-12-27-choose-what-to-watch-design.md` (what differs)

- [ ] **Step 1: An update of a real installation,** from `develop` to this branch, as in milestone 9. Expected: nothing is told by the update, checks take as long as before, `make backup` and `make restore` work with steps in a watch.
- [ ] **Step 2: Try to break it** the way real pages do: the Review Focus, by hand and with small scripts against the running app. Write down what happened.
- [ ] **Step 3: Update the documents.** The checklist gets a real page with a cookie banner, one with a popup, one with "Show more", and one with a login. The README loses "popups that cover a page can't be closed yet".
- [ ] **Step 4: Run everything.** Run: `make lint` and `make test`. Expected: all 18 groups pass.
- [ ] **Step 5: Commit** with the message `Milestone 10: prove it, and say what changed`.

---

## After the last task

A fresh reviewer reads the whole branch, with the Review Focus above. Then the product owner decides about merging.
