# Milestone 1 findings

**Status: in progress.** The tests against our own test site are done. The real phone and real sites are still to do, so there are no decisions yet.

## Saved sessions

| Tested on our test site | Result |
|---|---|
| Sign in once, then three checks in new browsers, for each storage kind: cookie, renewing cookie, local storage, IndexedDB, session storage | Works for all five |
| Session expires | Recognised as signed out for all five. The saved session isn't overwritten |
| Page doesn't load, or a challenge appears | Recognised as such, not as signed out |

**Learned**

- Session storage must be restored only once per tab. Restoring it on every page load undoes a token the site has just renewed.
- The checker's image needs `libatomic1` on top of `python:3.13-slim`, or Playwright doesn't start.

**Still to do:** a real login site, checked for 24 hours. **Decision:** none yet.

## Login browser

| Tested at 280 px in an emulated phone | Result |
|---|---|
| Sign in and save, including a dropdown and a pop-up | Works |
| Connection drops, or the phone unfolds, while typing | The page and the typed text are kept |
| Time from a key press to a new picture, on the same computer | About 80 ms |

**Learned**

- Playwright's live stream ignores the screen scale, so text is blurry on a phone. The spike uses the stream only to notice changes, and sends a sharp screenshot each time.
- The address shown must follow pop-ups. At first it kept showing the page behind, which is wrong just when a password is being typed.
- Dropdowns inside embedded frames aren't recognised yet. Some sites put their sign-in form in one.

**Still to do:** a real phone and a real sign-in page. **Decision:** none yet.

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
- Sites that renew cookies also do so when FlareSolverr visits. Those cookies must be saved, or the user is signed out.

**Still to do:** a real site behind Cloudflare. **Decision:** none yet.
