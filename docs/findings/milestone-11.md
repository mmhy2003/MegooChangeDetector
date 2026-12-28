# Milestone 11 findings

**Status: built on 28 December 2026.** Only tested with pretend pages. What real ones do is in the [checklist](../checklist.md), section 8.

## What was tested

| Tested | Result |
|---|---|
| The same image with another address, size, quality, crop by the page, a label on top, or as a background | No difference |
| Another photo, another colour of the same product, a product that has moved in the image | Told |
| Text or edges that move by a pixel or are drawn a little differently | Never counts |
| "Clearly" with steps of 2% at each check | Told once they add up to 5% |

| A slide show that changes every 3, 6, 9 or 14 seconds, an advert that is another one at each visit, a visitor counter, a gallery that loads while scrolling: 15 to 18 checks in a row of each | No change told. The slide shows and the advert "keep moving", the rest is fine |
| A banner that shows one of two or three pictures at random: 68 checks | One change told by mistake, see below |
| A popup in front, a picture that doesn't load, or not once, or never answers | A problem at most, and the other parts of the watch go on |
| Updating an installation that has rules and steps | Nothing told by the update, checks take as long as before, and a restored backup had the box and its pictures again |
| A box by touch at 280 px, with the mouse, with only the keyboard, and with numbers | Works |
| The new parts of the screen at 7 sizes, in light and dark, with large and widely spaced text | Every button can be reached |

## Learned

- **Holding still isn't enough.** An advert that is another one at each visit doesn't move while it's there. So the page is loaded once more before a difference is believed.
- **Even two visits aren't always enough.** A banner of which there are two shows the same one twice in every fourth case. My long trial told three changes by mistake in 16 checks. Now, once a part has looked different for one visit only, a difference has to be there at three checks in a row.
- **What flickers can look the same twice by chance.** So the last look is followed by five quick ones at uneven moments.
- **The review found five faults by trying things out,** all fixed and tested. The worst: a photo inside a banner that didn't load once was told as a change, and so was an advert that came late. And together with a tap that may only happen once, an advert led to a false change at every second check.
- **A cookie bar at the foot of the window** lies over the page in every picture. Accepting cookies would have been told as a change. The app remembers by name what lay over a part, so a permanent header doesn't hide a new popup either.
- **A box lands somewhere else if the images above it aren't there yet.** The page is scrolled through down to the box first, as for the picture that the user chooses on.
- **White logos on a transparent background** can't be seen on white. They're looked at on something dark.
- **Pictures of changes used to stretch what is as tall as the window.** They are now taken like those for choosing. The old way is only used if the browser doesn't manage in 12 seconds.
- **On the test site, a page from FlareSolverr never shows its images.** The browser takes such a page for one from the internet and blocks what it loads from a private address. Sites on the internet aren't affected.

## Limits

- A small price is about 0.1% of a banner, so even "a little" doesn't notice another digit. That's better watched as a number, and the README says so.
- A label that is part of the image, or another crop, counts as another picture.
- A banner that shows one of two pictures at random can still be told as a change once in a while. Hiding it helps. A real change of such a part is told two checks later.
- An advert that takes more than about 20 seconds to come can count as "keeps moving" for a check.
- If something above a box pushes everything down for a while, that is told twice. The screen says that tapping on a part is safer.
- A slide show that stands still for more than nine seconds is compared by the slide that is shown a few seconds after loading. If the site is slow one day, it can be another slide. Loading the page once more catches most of that.
- A part that something covers from the start is compared together with what covers it.
- What moves is only marked in the first 10,000 px of a page.
