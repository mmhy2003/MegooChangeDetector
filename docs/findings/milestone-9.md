# Milestone 9 findings

**Status: built on 27 December 2026.** Only tested with pretend pages. What real ones do is in the [checklist](../checklist.md), section 8.

## What was tested

| Tested | Result |
|---|---|
| Each rule with a real browser: a first reading, a near miss, and the real thing | Tells once, at the right moment. A near miss is quiet |
| A price of 50, 44, 43, 46 and 44 with "below 45" | Two alerts. 43 and 46 are on the ignored list, with the reason |
| A list that loads only half, or not at all, for one check | Nothing is told, also not when it's complete again |
| A button that is gone, that has moved, and a page that was rebuilt | Only the first is told as gone. The others are the problem "Can't find" |
| Updating an installation of version 1 that has watches, a wish with AI and changes | The first check tells nothing. Real changes are told as before |
| Setting up "below 45" by touch at 280 px, and with only a keyboard | Works |
| The chooser at 7 sizes, in light and dark, with large and widely spaced text | Nothing scrolls sideways, and every button can be reached |

## Learned

- **A taller window changes the page.** Until now, pictures were taken by making the window as tall as the page. A banner that fills the window then became as tall as the whole picture. The chooser asks for the picture in another way, which takes 1 to 3.5 seconds for 10,000 px. Pictures of changes are still taken the old way, and milestone 11 has to solve that, because it compares them.
- **Images further down are only loaded when someone scrolls there.** So the page is scrolled through before its picture. What only appears by scrolling isn't offered, because a check doesn't scroll. Milestone 10 brings that.
- **An entry of a list can't be known by its place.** When one is removed, the next one stands there. The first version of "it disappears" didn't notice. Now it knows the entry by its words, and which others there were.
- A price is often written with the old one next to it. That's two numbers, so the app offers the text instead. Selecting something smaller helps.

## Limits

- **Rules about a number or a word in an entry of a list still go by its place.** If entries are added above it, the app reads another one. That was so before, but "it falls below" makes it matter more. A part with a name of its own on the page isn't affected.
- "1.299" can mean two things. The app takes it for thousands unless the user says otherwise.
- "Something new is added" goes by lines. A new price inside an old entry counts as new, and so does "5 minutes ago".
- "A picture appears" knows pictures by their address. If the site gives a new address to one of them, it counts as new. If it does that to all at once, it doesn't.
- Many empty places have no height until something is in them. They can't be tapped, but what is around them can.
- What is inside an embedded frame can't be chosen.
