# Milestone 4 findings

**Status: closed on 26 December 2026, without real devices.** Alerts were tested from end to end, but against pretend push and Telegram services of our own. The product owner chose to skip the real phone and the real bot. The risks at the end are still open.

## What was tested

| Tested | Result |
|---|---|
| Turn on app alerts, a page changes, the alert arrives at the pretend push service, is decrypted there, and is shown by the app's own service worker in a real Chromium | Works |
| Tap the alert, get the same one twice, get one that can't be read, remove a device, sign out and in again | Works |
| No https, an iPhone without the app installed (by its user agent), notifications blocked | The app explains it |
| Connect Telegram, get a change, pause the watch from the chat, disconnect | Works |
| A stranger writes to the bot or taps a button; a wrong or old code; a group | Ignored |
| Every kind of refusal from both services, long texts, `<b>`, `&`, emoji, Arabic | Works |
| Two checkers at once, and a bot that another program uses | One listens. The second case is shown to the user |

## Learned

- Push services throw a message away at once if the device isn't connected, unless it says how long to keep it. Ours are kept for a day.
- Playwright's default browser refuses notifications. Its full Chromium shows them, and DevTools can hand it a push message. Subscribing with a real push service isn't possible there, so that step is replaced in the tests.
- A subscription that is sent to the server each time the app opens brings back devices that were removed elsewhere. It's only sent when it's new, or after signing in.

## Not tested, so still open

Check these at the start of milestone 5, which needs a real phone and an https address anyway.

1. **A real push service accepts our messages**, on Android and on an iPhone. Apple is the strictest about who the sender is: with no "Address of this app" we send `https://localhost`, which it may refuse. Turning alerts on over https fills in the real address.
2. **The alert arrives with the app closed**, and after the phone was switched off for 10 minutes.
3. **Tapping an alert** brings the app to the front. In the tests, a browser doesn't allow that without a real tap.
4. **The real Telegram** answers the way its documentation says, above all when it refuses a button's address.
