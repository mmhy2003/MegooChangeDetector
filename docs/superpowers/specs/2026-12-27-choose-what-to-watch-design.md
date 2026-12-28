# Choose what to watch: design

**Status:** approved on 27 December 2026.
**Mockups:** [layouts](../../design/selector.html) (A was chosen, B and C are there for comparison) and [getting the page ready](../../design/selector-ready.html). Open them in a browser.
**Builds on:** [the PRD](../../PRD.md), sections 4.3, 4.4, 4.6 and 4.7. Words are used as in its section 3.

**(my call)** marks what the product owner hasn't said, and can still change.

## 1. Why

The app can only compare the text of a part of a page. The product owner wants a screen like changedetection.io's visual selector: see the loaded page, point at any part, and say what counts as news about it. That includes pictures, and things that appear or disappear. Popups often cover the page, so the user must be able to close them, and the app has to do the same at every check.

**It works when** someone who knows no CSS and uses no AI can set up all of these on a folded phone: a price that falls below a value, a word that appears, a picture that is replaced, a new entry in a list, and a page behind a cookie banner.

### Not part of this

- **Typing, choosing from dropdowns and picking dates** before a check. The product owner left this out for now.
- JSONPath, jq, running one's own JavaScript, and tapping at a fixed position.
- Price graphs, and pictures inside alerts. Alerts link to the change, which shows the pictures.
- Sending pictures to AI.
- Choosing a part inside an embedded frame (iframe) or a web component. A drawn box covers those. Closing popups inside them does work, see 4.

### It would be a failure if

- A popup that doesn't show up today, a slow picture or an update of the app's own browser is reported as a change.
- A step quietly stops working, and the watch looks fine.
- The app taps on something other than what the user tapped on.
- Setting up a simple text watch takes longer than it does today.

## 2. Approaches

How the user sees and uses the page:

| | What it's like | Trade-off |
|---|---|---|
| **1. Live for getting ready, a picture for choosing** (picked, **my call**) | "Get it ready" shows a live page, built on the login browser. "Choose" takes a picture of that page and a list of everything on it, as the app does today | Choosing is instant, also on a slow phone. Two modes to explain |
| **Built in milestone 10** | The page stays open, but the screen shows a new picture of the whole page after each action, in 1 to 3 seconds, instead of a moving one | The same zoom and gestures on both sides, and it works on a slow connection. Agreed with the product owner on 28 December 2026 |
| **2. Live all the time** | One mode, the outline follows the finger | Every outline has to travel to the server and back. A long page can't be seen as a whole |
| **3. Pictures only** | Each tap loads the page again and shows a new picture | The least to build, but every tap takes seconds, and popups that come and go are hard to catch |

Showing the real site inside the app was ruled out: most sites forbid it, it would not be the page that the checks see, and it would run a stranger's scripts next to the user's data.

For the layout, the product owner was shown A, B and C. A was recommended and they raised no objection: **tap first, then say what matters**. From C comes one idea: likely parts have a thin outline, so it's clear what can be tapped.

## 3. The screen

**"Choose what to watch"** fills the whole window and opens from the watch form.

**New watch:** the user enters the address and presses "Load page". When it's loaded, the screen opens by itself, unless AI was asked to find the parts. Then the form shows what AI found, with a "Choose myself" button.
**Existing watch:** "Choose parts" on the edit form opens it. So does "Pick it again" when a part can't be found.
**Closing it** returns to the form with nothing lost. The watch is only saved with "Start watching" or "Save", as today.

At the top: a switch with **Get it ready** and **Choose**, the page's address, and Done.

- It starts in **Choose**, because most pages need nothing else. If something lies on top of a large part of the window, it starts in **Get it ready** and says "Something is in the way. Close it first." **(my call)**
- From 700 px wide, the page is on the left and the panel on the right. Below that, the panel is a sheet at the bottom that can be folded down to see the page.
- The page always has the layout that the checks see, 1280 px wide. On a phone it can be zoomed and moved.
- **Choose** shows the first 10,000 px of a page, instead of 4,000 today **(my call)**. What's below can be found with "Find on the page", but no box can be drawn there.

**In Choose**

- Tapping selects the smallest thing there. **Smaller** and **Larger** adjust that. On a desktop, an outline follows the mouse.
- Likely parts have a thin outline: numbers, pictures, headings and lists, at most 30 **(my call)**.
- Pictures, and empty places that are large enough to tap, can now be selected. Today only text can.
- **Find on the page** searches texts and the descriptions of pictures. It is also the way to choose with a keyboard or screen reader.
- **Whole page** and **Draw a box** are always there. On a phone, the box appears in the middle, with corners to drag, so that drawing isn't mistaken for scrolling. On a desktop it can also be drawn with the mouse, and it can be moved and sized with the arrow keys.
- The panel then asks **"Tell me when"**, and offers only what fits (section 5).
- What is already being watched is outlined and listed, and can be changed or removed there.
- The same part can be watched for two different things. The limit of 20 parts stays.
- CSS selector and XPath stay under "More options" on the form, now with the same "Tell me when".

## 4. Getting the page ready

The user uses a live page as they normally would. The app writes down each step, and repeats all of them, in order, before every check.

| Step | What it does |
|---|---|
| **Tap** | Presses the same thing again: "Tap “No thanks”" |
| **Scroll to the end** | Scrolls down until the page stops growing, for at most 15 seconds, and back up |
| **Hide a part** | The part isn't seen, read or compared. The user presses "Hide a part", taps on it, and adjusts with Smaller and Larger |

There is no step for waiting, because the app waits by itself until each thing is there and the page is calm. At most 20 steps. A step can be removed. The order can't be changed: remove it and do it again **(my call)**.

Hidden parts are hidden from the start, whenever they turn up, and their place stays empty so that nothing moves.

### Taps

- **What is written down** is which element it was and what it says. Before tapping, the app makes sure that both still fit. If the element has moved, it looks for the only other one with the same words and of the same kind. If it isn't sure, it doesn't tap. A button without words, such as "×", needs its description or its place to fit exactly.
- **"If it's there" or "Has to be there".** Every tap is one or the other. The app proposes "if it's there" for things that lie on top of the page, and "has to be there" for the rest. The user can switch.
- **If it's there:** the app waits for it, but at most 5 seconds for all such taps together, and goes on without it. It looks once more right before reading, because popups can be late.
- **If it's never there any more,** that can be fine: a site may remember that its cookies were accepted. So it isn't a problem by itself. The watch's page lists the steps, with when each was last needed. A popup that covers a picture is noticed anyway, see 6. The same goes for a hidden part.
- **Has to be there:** if it isn't, the page is loaded once more. If it's still missing, the check ends with the problem **Step didn't work**: "Can't tap “Show more”. The page has changed. Get it ready again." It never counts as a change, and it alerts like other problems.
- **Popups in frames and web components work.** Many cookie banners are built that way. If one can't be reached, it can be hidden.
- **Another page opens:** the app asks "This leads to another page. Watch that page instead?" Yes changes the address of the watch and starts over without steps. No keeps the step. The same goes for a new window, except that No closes it and drops the step.
- **Text fields and dropdowns** say that they can't be used here yet.
- **Questions from the page** ("Are you sure?") are always answered with No.

### What a tap can do

A tap is repeated at every check, for real. If a tap sends a form, or its words suggest buying, ordering, paying, sending, deleting, cancelling or subscribing, the app asks first: "This would be done again at every check. Keep this step?" It knows such words in English, Arabic, German, French and Spanish **(my call)**. The screen says plainly that it can't recognise every one. For a page with a login, it says so once more before the first tap.

A check sometimes loads the page a second time, to be sure. Ordinary taps are then repeated. A tap that the user was asked about is done **at most once in a check**, also after a crash. The app then goes without the second look, and leaves it to the next check **(my call)**.

### While the live page is open

- One at a time. Opening another one takes over. It closes after 5 minutes without input, and opens again with the steps done.
- Signing in to a site must stay possible meanwhile. For a page with a login, that login's checks wait, so that two visits don't use up each other's session. What the site renews is saved, as after a check.
- Going to **Choose** and back doesn't load the page again.
- If only FlareSolverr can load the page, scripts don't run there. The screen says that taps and scrolling don't work on this site. Hiding does.

## 5. Tell me when

Each part has one of these. "Decides" is who says whether a difference is worth an alert.

| Selected | Choices, the first is chosen at the start | Decides |
|---|---|---|
| **Text** | the text changes | AI, or always |
| | it contains … / it no longer contains … | the rule |
| | it disappears or comes back | the rule |
| **Number:** a short text with exactly one number | the number changes | AI, or always |
| | it falls below … / it rises above … | the rule |
| | it disappears or comes back | the rule |
| **Picture** | it's a different picture | the rule |
| | it looks different | the rule |
| | it disappears or comes back | the rule |
| **List:** several entries of the same kind | something new is added | AI, or always |
| | anything in it changes | AI, or always |
| | a word appears in it … | the rule |
| | a picture appears in it | the rule |
| **Empty place** | something appears in it | AI, or always |
| **Box** | it looks a little, clearly (chosen at the start) or very different | the rule |
| **Whole page** | the same as for a list | |

**"AI, or always"** is how the app works today: with a wish in the user's own words and a working model, AI decides. Without, every difference alerts. This makes "something new is added" together with "a flat below 900 with a balcony" possible.
**"The rule"** decides by itself, without AI. The alert then has the plain sentence.

To avoid two things with the same name, the field for the wish on the form is renamed from "Tell me when" to **"What matters to you, in your own words"** **(my call)**.

### Rules in detail

- **Crossing counts, not being there.** "Below 45" alerts when the price goes from 45 or more to less. It alerts again only after it was 45 or more in between. If it's already true when choosing, the screen says so.
- **It contains** is about crossing as well. **A word appears in it** is about entries: each new line with the word alerts, also if another one has it already.
- **Words** ignore upper and lower case, accents and extra spaces. A part of a word counts too.
- **Numbers:** the screen shows what the app understood, such as "Read as 1,299.00". If it can be read in two ways, such as "1.299", the user can switch, and the part keeps that choice. Arabic digits work.
- **No number any more,** or more than one: that is told once, because a missed change is worse. Then the app waits for the next number and compares it with the last one. So 50, "Sold out", 44 alerts twice with "below 45".
- **Something new is added** goes by lines: one that hasn't been there before. An entry that disappears, moves or comes back is not new. The app remembers the last 5,000 lines of a part for this. Two limits: a new price inside an old entry counts as new, and so does "5 minutes ago". The user can hide such a part.
- **Something appears in it** compares with the last check only. If the place was empty in between, the same text counts again.
- **A picture appears in it:** one that wasn't there at the last two checks, because a page can load only half of them once. Sites sometimes give all their pictures new addresses at once; that isn't news.
- **An entry of a list** that is watched for disappearing is known by its words and not by its place, because the next entry moves up when one is removed.
- **It disappears or comes back:** each of the two alerts. Something that is empty or can't be seen counts as gone. The page is loaded once more before the app believes it.
- **Gone or only moved?** It's gone if it isn't at its place, nothing like it is elsewhere, and what was around it is still there. If several things fit, or the surroundings are gone as well, the app can't know. Then it's the problem "Can't find", as today.
- For every other rule, a part that can't be found is the problem it is today, unless "May disappear" is on. With it, a missing part has no words, so "it no longer contains" alerts. For that rule, "May disappear" is proposed. A missing number is simply waited for.

### Several parts, and what doesn't match

- One check still makes one change. It alerts if any part of it is worth an alert. AI is asked only if no rule has said yes already, and only about the parts it decides on.
- When a number has changed but the rule says no, the change is kept in the list of ignored changes with the reason: "€48.00 isn't below 45". There, "Should have told me" is replaced by a link to change the rule, because there is no AI to correct.
- For every other rule, a difference that doesn't match isn't kept **(my call)**. The PRD's "nothing disappears" is about AI, which can be wrong. A rule does exactly what the user chose, and keeping every edit of a long page would bury the list. The current text of a part is always up to date on the watch's page.

## 6. Comparing pictures

- **It's a different picture** is about the image itself. A new address, size or quality of the same image is no difference, and neither is a label that the site puts over it.
- **It looks different** is about what can be seen there, with everything on top of it. A box always works this way.
- **How much:** a little is from about 0.5% of the surface, clearly from 5%, very from 25% **(my call**, to be tuned on the test site**)**. Tiny differences in how edges are drawn never count. For a picture, "it looks different" has the same three levels.
- **Compared with what:** the picture from the last change, or from setup. A difference that is too small doesn't move that starting point, so that many small steps add up.
- **Believed only when it's calm.** A new look has to be the same a few seconds later, as with text today. Animations are stopped where possible.
- **Something in the way:** if something else lies on top of the part, and didn't when it was chosen, nothing is compared. That is the problem "Something is in the way of “Product picture”. Get the page ready again." Text can still be read then, so text parts go on.
- **Things that always move:** the app looks twice when a part is chosen. If the two differ, it says "This moves by itself, so it can't be compared", and suggests hiding the moving part or choosing another. If it only starts moving later, the check ends with the problem **Keeps moving** for that part.
- **A picture that didn't load** isn't a change. The page is loaded once more, and then it's the problem "The picture didn't load".
- **An update of the app's browser** can draw everything slightly differently. After one, a difference below 5% quietly becomes the new starting point.
- **A box** stays at its place on the page. If something above it grows, it shows something else. The screen says so when drawing one, and that tapping on a part is safer. A part or box can be at most 4,000 px tall to be compared. If the page has become shorter than the box, that is the problem "Can't find".
- These watches always use the full browser. So does every watch with a tap or a scroll, and one that waits for something to appear or disappear, because only styles say what can be seen. The form says so instead of offering a choice.

**Built in milestone 11,** with these differences:

- The page is also loaded once more, at the first check and before a difference is believed. A part that looks different each time "keeps moving", such as an advert that is another one at each visit.
- A part that has looked different for one visit only does that again. For a while, a difference then has to be there at three checks in a row.
- How calm a part has to be depends on the level: up to half of it may differ from one look to the next. So a small counter in a large banner doesn't matter.
- If something was in the way when the part was chosen and is gone later, that isn't a change either. The new look quietly becomes the starting point.
- "It's a different picture" compares the image by itself, so nothing in front of it matters. A label that is part of the image, or another crop, counts as another picture.
- Embedded frames can also be watched for "it looks different".
- Behind a login, what moves is only found out at the first check, or while the page is open under "Get it ready".

**On the page of a change**, a picture part shows before and after next to each other, cut out, with the differences marked, above the pictures of the page. On a narrow screen they are below each other. Sentences: "Product picture is different", "Banner looks different (12%)", "Order button is gone", "A picture appeared in Gallery".

The starting picture is kept as long as the watch, also when old screenshots are deleted, and is part of the backup.

## 7. Rules for all of this

- **Existing watches** go on as they are: "the text changes", no steps, and "May disappear" as it was.
- **Changing** the address, the login or the steps starts every part over, without an alert. Changing what a part is told for, or its place, starts only that part over. Duplicating a watch copies steps and choices.
- **AI setup** looks at the page after the steps, and proposes the first choice for each kind of part: "the text changes", "something new is added", or for an empty place "something appears in it". It sets "May disappear" as today. It doesn't write steps or exact rules **(my call)**.
- **Time:** a check without steps or pictures is as fast as today. With them, it can take up to 150 seconds, and 240 with a login.
- **Safety:** pictures from websites are only ever opened inside the browser's container. The checker only compares screenshots that the browser made. The connection to the live page has the same protection as the login browser's. Nothing the user sees or taps there is written to a log, apart from the saved steps in the database.
- **Every screen** works from 280 px, with a keyboard, with a screen reader and in dark mode, as in the PRD.

## 8. Order of work

One design, three milestones. Each gets its own plan and is useful by itself.

| Milestone | Result |
|---|---|
| **9. Choose** | The new screen, selecting pictures and empty places, and all choices for text, numbers and lists, plus appearing and disappearing |
| **10. Get it ready** | The live page, taps, scrolling and hiding |
| **11. Pictures** | "It's a different picture", "it looks different", and boxes |

Popups come before pictures, because a popup ruins a comparison. Until milestone 11, a picture can only be watched for "disappears or comes back". Each milestone updates the PRD and the README. The PRD's "Later" list keeps "typing before a check" and loses "visual comparison".

## 9. How we'll know it works

The test site gets the pages this needs. Automated tests prove:

1. Each row of the table in section 5 alerts when it should. For each rule there's a near miss that doesn't alert. For numbers, it's in the ignored list.
2. A price that goes 50, 44, 43, 46, 44 with "below 45" alerts twice.
3. A popup that comes late, one that comes only sometimes, one in a frame and one in a web component are all closed, and none of them ever causes a change.
4. If the button of a step is replaced by "Order now" at the same place, nothing is tapped, and there's a problem.
5. A list that only loads by scrolling is read to its end, and an endless one ends in time.
6. The same image with a new address, size and quality is no difference. Another image is.
7. A difference that grows by 2% at each check is reported once it reaches the level.
8. An advert that is hidden never causes a change, and a part that keeps moving is a problem and not a change.
9. A part that moved, or whose surroundings were rebuilt, is never reported as gone.
10. A tap that the user was asked about happens once, also when the check has to look again.
11. Existing watches give the same results after the update as before it.
12. The whole of "It works when" in section 1 is done at 280 px, by touch, and once with only a keyboard.
13. Killing the browser or the checker while the live page is open leaves the app usable.

By hand, added to [the checklist](../../checklist.md): real sites with a cookie banner, a shop, and a page with a login.

## 10. Left to the builder

- Tables, endpoints, and how much code the live page shares with the login browser.
- How elements are written down and found again, within the rules in 4.
- How the two kinds of picture comparison work inside, within 6. The levels may be tuned.
- How likely parts, lists and things that lie on top are recognised.
- The words that count as risky, and the exact texts on the screens.
