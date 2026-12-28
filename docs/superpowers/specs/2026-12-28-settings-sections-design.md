# Settings in sections: design

Date: 28 December 2026. Size: a small change, only in the frontend.

## Why
Settings has grown into one long page. On a phone, changing one thing means scrolling past everything else. (The reason is
our reading of the request. The request itself: "I want the settings page to be tabbed, each section in a tab.")

The user chose the look from three mockups: a list of sections, beside the open section on a desktop, and before it on a phone.

## What the user sees

| Section | Below its name in the list | What's in it |
|---|---|---|
| General | Appearance, time zone, pictures | Appearance, time zone, how long pictures are kept |
| Alerts | App alerts, Telegram | App alerts, Telegram, the address of this app |
| AI | Models | The models |
| Cloudflare | FlareSolverr | Whether FlareSolverr is on |
| Account | Password, sign out | Change password, sign out |

**From 600 px:** the list is on the left and the open section on the right. The open one is marked. Settings opens with General.

```
Settings              | Alerts
  General             |
    Appearance, …     | [App alerts            ]
> Alerts              | [Telegram              ]
    App alerts, …     |
  AI               ●  | Address of this app
```

**Below 600 px:** Settings shows only the list. Tapping a section opens it in place of the list, with an arrow back.

```
[M] Settings              <- Alerts
+----------------------+  +----------------------+
| General            > |  | App alerts           |
| Alerts             > |  | ...                  |
| AI              ●  > |  +----------------------+
| Cloudflare         > |  | Telegram             |
| Account            > |  | ...                  |
+----------------------+  +----------------------+
```

**A red dot** is shown at a section that needs the user, so that no problem hides behind a closed section:
- Alerts: a way to be alerted that's in use has a problem (the same rule as on the home screen).
- AI: a model has a problem that the home screen would show.
- Cloudflare: FlareSolverr is on, but isn't answering.

Screen readers hear "Needs you" with the name of the section.

**Each section has its own address:** `/settings/general`, `/settings/alerts`, `/settings/ai`, `/settings/cloudflare`,
`/settings/account`. Reloading stays there, and the browser's back button works. "See the settings" and "Turn on" on the
home screen, and the link in the form of a watch, open the right section.

## Goals
- Each setting is found without scrolling past others, on every width from 280 px.
- Folding or unfolding a phone keeps the open section and what was typed.

## Not part of this
- New settings, or changes to how the current ones work.
- A warning about text that isn't saved. Going to another section drops it, as leaving Settings does today.
- A search for settings.

## Limits that stay
No sideways scrolling at 280 px, all by keyboard, text contrast of WCAG AA, light and dark, reduced motion, forced colours.
Red is only for what needs the user.

## Approaches
1. **A page for each section, with the list in the layout around them (chosen).** The home screen does the same with its list of
   changes, so the arrow back, the folding and the two columns are built and tested already. Each page loads only what it needs.
2. **One page that shows and hides its sections in the browser.** Typed text would survive going to another section. But
   everything is loaded each time, and the addresses, the back button and the phone's list have to be built by hand.
3. **One page with the section in its address (`/settings?section=alerts`).** Little to move, but it's a second way of doing
   what the home screen does with pages.

The choice between these was left to the builder.

## Calls made by the builder
- They're links in a menu called "Settings", not tabs in the technical sense, as each one opens a page.
- `/settings` shows General on the right from 600 px, and only the list below that. It doesn't redirect, as the server can't
  know the width. So folding a phone at `/settings` itself shows the list, and not General. Nothing typed is lost, as General
  saves each choice at once.
- The list is about a third of the width, between 192 and 288 px. The settings keep their greatest width of today (448 px).
- The old addresses with `#alerts` and `#ai` were only used inside the app. They aren't kept, and open Settings itself.
- The test alert on a phone opens Alerts, instead of the top of Settings.
- Texts that send the user to Settings name the section, such as "Open Megoo from there, and come back to Settings".

## How we know it works
- The complete set of tests passes. Those that use Settings open the right section.
- The five pages join the check of every screen (280, 344, 390, 720 and 1280 px, light and dark).
- New tests: the list and the arrow back on a phone, General beside the list on a desktop, the links from the home screen,
  the red dot for each of the three reasons and its going away, folding with half-typed text.
