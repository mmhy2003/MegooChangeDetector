# Milestone 8 findings

**Status: built on 27 December 2026.** With it, version 1 is complete as far as it can be tested here. What only real devices, accounts and sites can show is in the [checklist](../checklist.md), and none of it has been done yet.

## What was tested

| Tested | Result |
|---|---|
| One action for many watches, two at the same time in opposite orders, and while watches are being checked | One after the other, never half of each, and no deadlock |
| Backup and restore with a real installation | Everything is back: rows, pictures, and secrets that can be opened |
| A backup while pictures come and go | Works |
| Restoring a damaged file, one that isn't a backup, one from a newer version, one with a path or a link that leads elsewhere | Refused. Nothing changes, and the app goes on |
| Stopping a restore while it restores the database, while it restores pictures, and at the swap | The old data, or in the last case the restored one. The app runs again each time |
| Restoring with another `ENCRYPTION_KEY` | It says so first. Afterwards the app runs, and only the stored secrets are lost |
| An older backup | Is brought up to date |
| Every screen at 7 sizes, in light and dark, with long German and Arabic names. Up to 390 px also with text twice as large and widely spaced | 29 of 34 checks failed at first, all pass now |
| The way from an empty folder to a running app, a backup, and a move to a second installation, following only the README | Works. Two mistakes in it were corrected |
| The repository and its whole history, for secrets, private names and real sites | None. But every commit has its author's name and e-mail address |

## A large installation

200 watches, 20,000 changes, 5,000 pictures, on a server from 2013.

| | Time |
|---|---|
| Home, watches, one watch, settings | 0.8 to 1.1 seconds each |
| Pausing 200 watches | 0.8 seconds, and 2.5 the first time |
| Backup, 294 MB | 44 seconds |
| Restore, with the backup it makes first | 105 seconds |

## Learned

- The review broke backups and restores on purpose, and found three faults. A backup failed when a check replaced a picture at the same time. Ctrl+C at the moment of the swap reaches `docker` although the script ignores it, so the script now asks the database what has happened. And a restore that was cut off could damage a picture of the current data. All three are fixed and tested.
- A column in CSS grows with its longest word by default. That one rule was behind most screens that scrolled sideways. Now columns stay within their place, and long words break.
- The list of watches asked the server ahead for every watch in sight. That made opening one take almost twice as long.
- `docker compose` creates networks in parallel, and gives up at the first that it can't create. What it was still creating stays.

## Limits

- After a power cut in the middle of a restore, the app stays stopped with its old data, until `make up`.
- Old backups aren't deleted by themselves.
- Text twice as large is only checked on phones. On wide screens it should work, but nothing makes sure of it.
- With very large text, the menu of a phone shows words without icons.
