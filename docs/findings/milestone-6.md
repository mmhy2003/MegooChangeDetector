# Milestone 6 findings

**Status: built on 27 December 2026, without a real site.** Everything here was tested with the real FlareSolverr against our own test site, which only pretends to be Cloudflare. The product owner chose to skip the real sites. So whether this helps on any of them is unknown.

## What was tested

| Tested | Result |
|---|---|
| The site accepts FlareSolverr's clearance in our browser | One question to FlareSolverr, then every check uses the clearance until the site asks again |
| The site accepts it only from FlareSolverr's own browser | The app reads the page that FlareSolverr got. Areas, pictures and changes work |
| The site never lets us in | A problem, never a change. Asked again after 1, 2, 4, 8, 16 and then every 24 hours |
| With a login that needs only cookies | Works both ways, renewed cookies are kept, and an expired session is still noticed |
| With a login that needs more than cookies | Works only where the site accepts the clearance in our browser |
| The user passes the check by hand while signing in | The app keeps that for its watches |
| FlareSolverr killed while it was working | Another watch was checked 7.7 seconds later. The one that waited said that FlareSolverr isn't answering, tried again by itself after 5 minutes, and got through |
| FlareSolverr hangs | It isn't asked for 5 minutes, so other checks go on |
| 25 minutes with 12 watches, a check per minute each: 8 on challenged sites, 4 on others | 16 of 16 changes recorded, none false, nothing restarted. At most 176 MB in the checker, 283 in the browser and 612 in FlareSolverr |
| How long the 4 others wait for their turn in that run | At most 24 seconds, instead of 50 before checks that wait for FlareSolverr let others go first. The plan wanted 11.5. A 9-minute run without new challenges showed when: up to 22 seconds at the start, where the test makes all 12 due at once, and up to 7.8 after that |
| Cookies in the logs of all containers, FlareSolverr's included | None |

## Learned

- Until this milestone the app's browser said "HeadlessChrome" in every request, on every site. Now it runs the full Chromium and says the same thing in headers, scripts, workers, frames and pop-ups. It still says that a program controls it.
- That browser needs more memory: 246 MB after 50 pages instead of 191, and at most 388 instead of 281.
- Playwright's ready-made server ignores launch options without saying so. A small script of ours (`browser/server.js`) starts the browser instead.
- FlareSolverr sets the cookies it's given on whatever page it has landed on. After a redirect, that can be another site. Every cookie is now sent with its own domain, so that Chromium refuses it there.
- FlareSolverr sometimes looks at a page while it's loading again, and gives up with "no such element". The app asks it once more.
- FlareSolverr logs cookies at level INFO, and calls Google when it starts. Both are turned off.
- Compose leaves a container running when its profile is turned off. `make up` removes it.

## Limits

- **A page that only FlareSolverr can read has no status code.** It always reports 200. If such a page disappears, the app may see its "not found" page as a changed page, or as an area that's missing.
- The first check after the way in changes can find a difference that isn't one, because the two browsers differ in language.
- FlareSolverr's Chrome is older than the app's: 152 against 161. After updating it, the solver tests say whether `IDENTITY` must change.
- When a check is stopped, FlareSolverr still finishes its page.

## Not tested, so still open

1. **Real sites behind Cloudflare**, from home and from a rented server. Which of the two ways works, how long a clearance lasts, and whether Turnstile is ever passed.
2. The open points of [milestone 5](milestone-5.md) and [milestone 4](milestone-4.md).

To find out, turn it on, add a watch for a site that blocks you, and look at what the watch says.
