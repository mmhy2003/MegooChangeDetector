# Sidebar and name: design

Date: 28 December 2026. Size: a small change. Mostly the frontend, and the name in a few texts of the backend and scripts.

## Why
The product owner wants the menu to be nicer to use, pages to have more room on a desktop, and the app to be called
"Change Detector". (The first two reasons are our reading of the request. They didn't object to it.)

They chose from mockups: a button at the top that collapses the sidebar, a theme switcher of three buttons at the bottom, and
a movement of its own for each menu icon. They also chose to change the name everywhere, and not only in the sidebar.

## 1. The name

| Where | Name |
|---|---|
| Sidebar, sign-in, setup, texts in the app, alerts, Telegram, messages of the scripts, README, PRD, checklist | Change Detector |
| Browser tab | `Changes · Change Detector` |
| Installed app, full name | Change Detector |
| Below the app's icon on a phone | Detector, as the full name would be cut off |

**These keep the old name,** as nobody sees them in the app and changing them would break something:
- The Compose project `megoo-change-detector`. With another name, an installation would start with an empty database.
- The session cookie and what the browser stores. Everyone would be signed out.
- The names of backup files, and what a backup is recognised by.
- The repository, its address and its folder. The logo stays as well.

An app that's already installed stays installed. Whether and when a phone shows the new name is up to the phone. On an iPhone,
the app has to be removed from the Home Screen and added again. The README says so.

## 2. Collapsing the sidebar

```
Open, 240 px                    Collapsed, 80 px
[M] Change Detector   [▯]       [M]
                                [▯]
 ~  Changes                      ~
 o  Watches                    Changes
 ...                            ...
```

- From 1024 px. Below that, the sidebar is always narrow and has no button, as today. A phone has the bar at the bottom.
- Collapsed, it looks like the narrow menu that tablets have today: words below the icons.
- The open sidebar is 240 px wide instead of 224, or the name and the button don't fit next to each other.
- The button says "Collapse menu" or "Expand menu", also when pointing at it, and tells screen readers whether the menu is open.
- The browser remembers the choice for a year. The first picture of a page is already right, without a jump.
- The change of width takes about 0.2 seconds. What's typed on the page, and its place, stay.

## 3. The theme switcher
- Three buttons at the bottom of the sidebar: Device, Light and Dark, as icons with their name when pointing at them. Side by
  side when the sidebar is open, on top of each other when it's narrow, also on tablets.
- It's the same choice as "Appearance" under Settings, General, which stays. When both are in view, they change together.
- Not on phones: the bar at the bottom has no room, and the choice is in Settings.
- In a window too low for it, such as that of a folded phone held sideways, it's left out. The menu entries come first.

## 4. Movement of the menu icons
On a click, tap or Enter, the icon moves once, within 0.6 seconds. Opening the page doesn't wait for it.

| Entry | Movement |
|---|---|
| Changes | The line draws itself |
| Watches | The eye blinks |
| Logins | The lock opens and closes |
| Settings | The sliders slide |

Everywhere: open, narrow, and in the bar on phones. Clicking the entry of the open page moves it too. With reduced motion,
nothing moves.

## Goals
- Each of the four parts works by keyboard and screen reader, in light, dark and forced colours.
- Nothing scrolls sideways, and no menu entry is out of sight, at every size that's tested today.

## Not part of this
- Another logo, other icons, or other entries in the menu.
- A shortcut key for collapsing, or a collapsed bar on phones.
- Movement of other icons.

## Approaches
**Remembering the collapsed sidebar**
1. **A cookie that the server reads (chosen).** The server draws the right width at once. "Not now" about alerts works this way.
2. The browser's own storage. The server doesn't know it, so the sidebar would jump at each load, or need a script before the page.
3. In the account, on all devices alike. It's about the screen in front of you, so a laptop and a large screen would argue.

**Moving the icons**
1. **CSS on the parts of today's icons (chosen).** No new package, and reduced motion is already dealt with for all CSS movement.
2. A library such as Motion or Lottie. More to download for four small movements.
3. A set of animated icons. The icons would no longer match the others.

The choice was left to the builder.

## Calls made by the builder
- The three buttons are the ones of "Appearance", in a small form, and not a second implementation.
- "Detector" below the icon on phones. The product owner has seen this and agreed.
- The older plans and findings under `docs/` keep the old name, as they describe what was.

## How we know it works
- New tests: collapsing and expanding, by mouse and keyboard; still collapsed after a reload, from the first picture on;
  the theme changes in both places together; each icon moves once on a click, and not with reduced motion; the switcher is
  left out on phones and in low windows.
- The check of every screen also runs with a collapsed sidebar at 1280 px.
- A search finds the old name only where it's meant to stay.
- The complete set of tests passes. That includes the check of every screen, which was skipped for the settings.
