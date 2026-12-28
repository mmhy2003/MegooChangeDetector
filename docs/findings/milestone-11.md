# Milestone 11 findings

**Status: built on 28 December 2026.** Only tested with pretend pages. What real ones do is in the [checklist](../checklist.md), section 8.

## What was tested

| Tested | Result |
|---|---|
| The same image with another address, size, quality, crop by the page, a label on top, or as a background | No difference |
| Another photo, another colour of the same product, a product that has moved in the image | Told |
| Text or edges that move by a pixel or are drawn a little differently | Never counts |
| "Clearly" with steps of 2% at each check | Told once they add up to 5% |

RESULTS

## Learned

- **Holding still isn't enough.** An advert that is another one at each visit doesn't move while it's there. So the page is loaded once more before a difference is believed.
- **A cookie bar at the foot of the window** lies over the page in every picture. Accepting cookies would have been told as a change. The app remembers by name what lay over a part, so a permanent header doesn't hide a new popup either.
- **A box lands somewhere else if the images above it aren't there yet.** The page is scrolled through down to the box first, as for the picture that the user chooses on.
- **White logos on a transparent background** can't be seen on white. They're looked at on something dark.
- **Pictures of changes used to stretch what is as tall as the window.** They are now taken like those for choosing. The old way is only used if the browser doesn't manage in 12 seconds.
- **On the test site, a page from FlareSolverr never shows its images.** The browser takes such a page for one from the internet and blocks what it loads from a private address. Sites on the internet aren't affected.

## Limits

- A small price is about 0.1% of a banner, so even "a little" doesn't notice another digit. That's better watched as a number, and the README says so.
- A label that is part of the image, or another crop, counts as another picture.
- Something that changes at random between two looks that happen to be the same, at each of four looks, can be told as a change. The more often it changes, the less likely that is.
- A slide show that stands still for more than nine seconds is compared by the slide that is shown a few seconds after loading. If the site is slow one day, it can be another slide. Loading the page once more catches most of that.
- A part that something covers from the start is compared together with what covers it.
- What moves is only marked in the first 10,000 px of a page.
