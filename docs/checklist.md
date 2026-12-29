# What to try before relying on it

Everything in Change Detector is tested automatically, but only against pretend sites and services of its own. These checks need real devices, accounts and sites, so only you can do them. The most important ones come first.

Tick what works, and write a few words under what doesn't. **This repository is public: no names of sites, no addresses, no tokens.** "A shop" or "site A" is enough.

You need the app running where you'll really use it, best with an `https://` address (see [Where it runs](../README.md#where-it-runs)). App alerts don't work without one.

## 1. Signing in to a real site

This is what the app is for. About 10 minutes, and a look the next day.

- [ ] On your phone, open **Logins**, add one, and sign in to a site you use. The keyboard opens at the first tap, small text can be read, and the password isn't among the keyboard's suggestions.
- [ ] Choose **Save session** on a page that only you can see. The app says "Signed in".
- [ ] Add a watch with this login. It shows what you see there yourself.
- [ ] A day later, it's still checked without asking you to sign in.

If the app says that it can't tell whether you're signed in, save the session on another page, such as your account's overview. If the site signs you out every few hours, that's the site's rule: **Sign in for me** is made for that.

## 2. Sign in for me

- [ ] Turn it on for this login. The app tries it at once and says that it worked.
- [ ] On the site itself, sign out everywhere, if it offers that. At the next check, the watch goes on by itself.

It can't enter codes or solve captchas. Then it asks you, as without it.

## 3. App alerts

For each device: under **Settings**, **Alerts**, turn alerts on, and choose **Send test**.

- [ ] Android: the test arrives with the app closed. A tap opens the app.
- [ ] iPhone: the same, after adding the app to the Home Screen.
- [ ] A computer: the same.
- [ ] Switch a phone off for 10 minutes, and send a test in the meantime. It arrives when the phone is on again.
- [ ] A real change of a page arrives, and a tap opens that change.

If nothing arrives, look at what **Settings**, **Alerts** says about app alerts, and check that the "Address of this app" there is right.

## 4. Telegram

- [ ] Connect a bot with the steps under **Settings**, **Alerts**. The app asks whether it's you.
- [ ] A change arrives. **Open page**, **Pause** and **Resume** work.
- [ ] With AI: **Not useful** answers "Thanks. AI will remember that."

## 5. A real AI model

- [ ] Add a model under **Settings**, **AI**. It says "Works."
- [ ] Run `make try-ai`. "Missed" and "Failed" are 0. A few too many alerts are fine. With a hosted model, this costs a few cents.
- [ ] Add a watch for a real page with "What matters to you". It takes less than a minute, and AI finds the right part.
- [ ] After a week: look at what AI ignored. Was anything among it that you'd have wanted to hear about?

If it misses something, try a larger model, or say more exactly what you want to hear about.

## 6. Sites behind Cloudflare

Only if a watch says "Cloudflare asks for a check".

- [ ] Turn on FlareSolverr (see [the README](../README.md#watch-sites-behind-cloudflare)). For two or three such sites, write down whether the watch works after that, and whether it still does a day later.

Some sites never let the app in. That's expected, and the watch says so.

## 7. Backup

- [ ] Run `make backup`. Copy the file and your `ENCRYPTION_KEY` to another computer.
- [ ] Restore it there, as the README says. Your watches, pictures and logins are there. Stop that installation afterwards, or both check your pages.

## 8. Choosing parts of real pages

- [ ] A shop: choose a price, and "it falls below" a value just under it. The app reads the number right.
- [ ] A page with a list, such as news or offers: choose the list, and "something new is added". After a few days: did you hear about new entries, and only about those?
- [ ] A page with pictures: they can be seen, also far down, and be selected.
- [ ] A button or a notice that comes and goes: "it disappears or comes back".

And getting pages ready:

- [ ] A page with a cookie banner, and one with a popup: close them under **Get it ready**. After a few checks, the watch has neither a problem nor a false change.
- [ ] A page with "Show more", or one that loads more while you scroll. The whole list is there.
- [ ] An advert or something else that changes all the time: hide it.
- [ ] A page behind your login: get it ready, and see a day later that you're still signed in.

And comparing pictures:

- [ ] A shop: choose a product picture, and "it's a different picture". After a few days there was no false change, also if the site has changed its addresses or sizes.
- [ ] Draw a box around a banner on your phone, folded and unfolded. Drawing doesn't get in the way of scrolling.
- [ ] A page with adverts or a slide show: a part next to them causes no false change. A part with them in it says that it keeps moving, and hiding them helps.
- [ ] Look at a change of a picture: are the right places marked, and is "Clearly" the right amount for you?

If the app can't find a part again although it's still there, write down what kind of page it is.

## 9. Watching an API

- [ ] One that needs a key: enter it under **Request options**, and choose a value. A day later it's still checked, and **Edit** shows the key only as "Saved".
- [ ] One with a list: choose a value of one entry, and "something new is added" for the list. After a few days: did you hear about new entries, and only about those?
- [ ] One with an avatar or another picture: **Show as** suggests **Picture**, and after a few days there was no false change.
- [ ] One with a video: it plays on your phone, also after jumping forward. A day later, too, or it says that the address may have expired.
- [ ] One in your home network, if you have any, such as a smart home.
- [ ] One behind Cloudflare, if you know any. The watch says that it asks for a check, and there's no false change.

## 10. Reading and listening

- [ ] Set your phone's text to the largest size. Everything can still be read and reached.
- [ ] Turn on the screen reader (TalkBack, VoiceOver) for a few minutes: open a change, pause a watch, and choose a part of a page through "Find on the page".
- [ ] On a folded phone: every screen is usable, also held sideways.

## When something doesn't work

`make logs` shows what the app is doing. It never shows passwords, sessions or keys. Still, look at it before you pass it on.
