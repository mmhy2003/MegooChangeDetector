# Milestone 1 findings

**Status: closed on 26 December 2026, without real-world tests.** Everything here was tested against our own test site. The product owner chose to skip the real phone and real sites and carry on. Those checks move to milestones 5 and 6, so the risks below are still open.

## Saved sessions

| Tested on our test site | Result |
|---|---|
| Sign in once, then three checks in new browsers, for each storage kind: cookie, renewing cookie, local storage, IndexedDB, session storage, renewing session storage | Works for all six |
| Session expires | Recognised as signed out for all six. The saved session isn't overwritten |
| Page doesn't load, or a challenge appears | Recognised as such, not as signed out |

**Learned**

- Session storage must be restored exactly once per tab, before the site loads, through an empty page at the site's address. Restoring it on every page load undoes a token the site has just renewed. Keeping a "done" marker in the page's own storage isn't enough, because some sites clear it.
- A slow page can look signed out at first. Signs of being signed out must hold for a second before they count.
- Open question for milestone 5: a 401 or 403 is treated as signed out, but a firewall or rate limit can send the same answers.
- The checker's image needs `libatomic1` on top of `python:3.13-slim`, or Playwright doesn't start.

**Decision: Continue.** Not tested: whether a real site stays signed in for 24 hours. Check this in milestone 5.

## Login browser

| Tested at 280 px in an emulated phone | Result |
|---|---|
| Sign in and save, including a dropdown and a pop-up | Works |
| Connection drops, or the phone unfolds, while typing | The page and the typed text are kept |
| Time from a key press to a new picture, on the same computer | About 80 ms, measured once by hand |

**Learned**

- Playwright's live stream ignores the screen scale, so text is blurry on a phone. The spike uses the stream only to notice changes, and sends a sharp screenshot each time.
- The address shown must follow pop-ups. At first it kept showing the page behind, which is wrong just when a password is being typed.
- Taking a screenshot during a resize puts the old size back. This broke unfolding about one time in five until the two were kept apart.
- Passwords must go through a password field on the phone too, or its keyboard may learn them. Check this on a real phone.
- Typing arrives as text, without key presses. Sign-in codes split over several boxes may not move to the next box. Check this on a real site.
- Dropdowns inside embedded frames aren't recognised yet. Some sites put their sign-in form in one.

**Decision: Continue.** Not tested: a real phone, especially whether the keyboard opens on the first tap, and a real sign-in page. Check these at the start of milestone 5, before building the final version.

## Cloudflare

| Tested against our fake challenge | Result |
|---|---|
| Our browser alone | Blocked, as intended |
| FlareSolverr's clearance used in our browser, also together with a login | Works |
| FlareSolverr loads the page itself, with the login's cookies | Works |
| Later checks reuse the clearance | Works |

The fake challenge only ties clearance to the browser's identity. Real Cloudflare checks more, so this shows that our side works, not that real sites will accept it.

**Learned**

- Playwright 1.66.1 is Chromium 161, but FlareSolverr 3.5.2 says it is Chrome 152. Our browser copies that identity, so it claims to be nine versions older than it is, which a site could notice. No Playwright release has Chromium 152. The closest are 1.62.0 (151) and 1.63.0 (153). If real sites refuse the clearance, try 1.63.0 first.
- FlareSolverr writes every cookie it receives to its log by default. Milestone 6 must set `LOG_LEVEL=warning`, and test that the log stays clean.
- FlareSolverr's own Chrome sometimes doesn't start ("session not created"). It happened once in our runs. Trying again once is enough, and it must not be reported as a problem with the site.
- Sites that renew cookies also do so when FlareSolverr visits. Those cookies must be saved, or the user is signed out.

**Decision: Continue, with the risk open.** Not tested: whether real Cloudflare accepts the clearance. Check this at the start of milestone 6. If neither way works there, the product owner decides whether to keep FlareSolverr.
