# Milestone 10 findings

**Status: built on 28 December 2026.** Only tested with pretend pages. What real ones do is in the [checklist](../checklist.md), section 8.

## What was tested

| Tested | Result |
|---|---|
| A popup in the page, in a web component, in a frame, in a frame from another site, and in a component in a frame | Closed each time, also when it comes late, only at every second visit, or never |
| "Accept all (12)" that is "ACCEPT all (3)" the next time, or somewhere else on the page | Tapped |
| Another button at the same place, two with the same words, one that something else covers | Not tapped |
| A page that is never quiet, that loads more while scrolling, that loads itself again after a tap | Works, see below |
| A tap like "Order now", with a part missing, a later step that fails, and a checker that dies | Done once, counted by the site |
| Three things that aren't there | The check waits 5 seconds for all of them together |
| A login whose session is renewed on every page | Works afterwards, and its checks wait while the page is open |
| Closing the page, 5 minutes without a tap, another window, a stopped browser, a stopped checker | The screen says so, and what was done stays |
| The screen at 7 sizes, in light and dark, with large and widely spaced text, by touch and with only a keyboard | Every button can be reached |

## Learned

- **No second live view was needed.** The page stays open in the checker, and the screen and the checker only meet in the database. That made a connection of its own, its interruptions and its security unnecessary.
- **"Nothing happened" is hard to see.** A cookie bar in a web component is neither in the page's text nor in the list of its parts. The app also compares what can be tapped.
- **Pages that are never quiet** made every tap take 13 seconds. While someone is waiting, the app waits 3 seconds at most, and looks once more a little later.
- **A picture of the page needs scrolling,** or images are missing. But that also loads more entries in endless lists, which a check wouldn't see. If a page does that, it isn't scrolled without being asked.
- A fault from milestone 9 came up: behind a login, a change that only a rule notices, such as an icon that is gone, was believed without making sure that the user is still signed in.

- **The review found four faults that would have made a watch blind without a word,** all fixed and tested. A tap that leads to a slow page counted as failed although it was done. A careful tap behind a login never noticed that the session had ended, and a doubt threw away a session that the site had just renewed. And hiding something around a watched part hid that as well.

## Limits

- What a tap sets off without a trace on the page can't be a step.
- On a page that loads more while scrolling, images further down can be missing in the picture until "Scroll to the end" is a step.
- Behind a login on a site that only FlareSolverr gets into, a page can't be got ready.
- A web component that lets nobody in can't be tapped into, but it can be hidden.
- A very quick popup, which comes and goes by itself, can end up in a picture.
