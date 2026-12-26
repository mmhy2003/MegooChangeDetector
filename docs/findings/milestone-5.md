# Milestone 5 findings

**Status: built on 26 December 2026, without a real phone or a real site.** Everything here was tested against our own test site. The product owner chose to skip the real tests again. The risks at the end are still open, and they are about the main reason this app exists.

## What was tested

| Tested | Result |
|---|---|
| Sign in once through the login browser, then ten checks, for each storage kind: cookie, renewing cookie, local storage, IndexedDB, session storage, renewing session storage | Works for all six |
| Two-step sign-in, a dropdown, a pop-up, code boxes, a form in a frame of another site | Works |
| The session ends, also on a site that shows everyone something at the same address | One alert, no change, the watches wait, and go on after signing in |
| A firewall or outage answers someone who is signed in (403, 429, 503) | A problem of the site. The session is kept, and nobody is asked |
| **Sign in for me**: works, wrong password, code asked for, checker stopped halfway, sign-in page moved or gone | Tries once, and types the password only where it worked the first time |
| Losing the connection and unfolding while typing | The page and the text are kept |
| 27 minutes with 10 watches and 3 logins, a check per minute each, 7 changes of the site and 7 expiries | 70 of 70 changes recorded, none false, one alert per expiry, never two checks of one login at once. **Sign in for me** recovered all 7 times. Memory grew by 4% in the checker and shrank in the browser |
| Passwords, users and cookies of the test site in the logs of all the app's containers | None |
| Checker killed while someone signs in | The screen says so after 0.1 seconds, and signing in works again with the next checker |

## Learned

- Comparing the test page with and without the session tells signed in from signed out in any language, and needs no text from the user. It has to be confirmed for every change and every renewed session, which costs one more page load on sites that renew it.
- A page that says "Log in" until its scripts have run looks signed out. That has to hold for 4 seconds before it counts.
- The type of a field that React manages must be part of its state. Set directly, it was reset with every picture, and a password field became a text field again.
- At level DEBUG, the WebSocket library logs every message, with what the user types. The app filters that.
- Some code boxes ignore text that just appears, and need key presses.

## A limit that can't be avoided

Some sites give a new session with every visit and end the old one. If the checker is killed at that moment, the new session is lost, and the user has to sign in again. A normal stop, such as an update, lets checks finish first.

## Not tested, so still open

1. **Whether real sites keep the session** for a day or longer, and accept it in a new browser with the same identity.
2. **A real phone:** whether the keyboard opens at the first tap, whether small text is readable, and whether the password stays out of the keyboard's suggestions.
3. **Sign in for me** on real sign-in pages. It looks for ordinary username and password fields.
4. The four open points about alerts in [milestone 4](milestone-4.md).

Check these before relying on the app for something important.
