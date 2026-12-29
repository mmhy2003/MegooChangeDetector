# Pictures, video and sound from an API: design

Date: 30 December 2026. Size: a project. Extends [watching an API](2026-12-29-api-watches-design.md), which stays as it is where this
says nothing.

## Why
APIs often give the address of a picture, a video or a sound. Today the app shows that address as text: twelve lines for an avatar.
The product owner wants to see the media instead. We take it to be so that they see it at a glance, and hear about it only when it's
really something new. (That's our reading. They didn't object to it.)

Two things make this more than a matter of showing it:
- **The address isn't the media.** Many sites sign their addresses. What follows the `?`, and often the name of the server, changes
  while the file stays the same. "It changes" then alerts about nothing.
- **Addresses expire,** sometimes within days. And some sites refuse to have their files shown on other sites.

They chose: a type that the app suggests and that can be changed; pictures, video and sound; and playing through the app.

## Goals
- Pictures are shown, kept and compared as pictures. Video and sound can be played on the watch's page.
- The right type is there without choosing it, in most cases.
- No alert when only the address is new, and none when something doesn't load.
- It works with sites that refuse to be shown elsewhere.

## What would make it a failure even if it works
- An alert every hour, because an address was signed anew.
- A new avatar that nobody hears about.
- The API's key arrives at the site of a picture or video.
- A picture or video made to do harm reaches the database, runs a script in the app, or stops the checks.
- Someone who isn't signed in can fetch things through the app, or somebody can have it fetch any address they like.
- Watches that exist already behave differently.

## Not part of this
- Pictures inside a list or group that is watched as a whole. A single value in it can be chosen, such as the picture of the first entry.
- Keeping, comparing or downloading video and sound, and playing them from older changes.
- Live streams (`.m3u8`, `.mpd`), and drawings in SVG.
- Pictures that need the API's key, even on the same site. The request for them has no key.
- Pictures in alerts. As for web pages, the alert is in words and leads to the change.
- Anything about web page watches.

## 1. Choosing a value

```
Name          [Avatar                    ]
Show as       [Picture                  v]      Text, Picture, Video, Sound
Now:          [ picture ]
Tell me when  [it's a different picture v]
[ ] May disappear                   Remove
```

- **Show as** is there only for a text that is an address: it starts with `http://`, `https://` or `//`, or it's a path like
  `/media/a.jpg` that ends like a media file. A path belongs to the API's site.
- **The suggestion** comes from the end of the path, without what follows the `?`:

| Ends in | Suggestion |
|---|---|
| jpg, jpeg, png, webp, gif, avif, bmp | Picture |
| mp4, m4v, webm, mov, ogv | Video |
| mp3, m4a, aac, ogg, oga, opus, wav, flac | Sound |
| something else | by the value's name: avatar, image, img, photo, picture, thumbnail, logo or icon is a picture; video a video; audio a sound. Otherwise Text |

- With **Picture**, "Now" shows the picture itself. The app fetches it for that. If it doesn't load, it says why, and the watch can
  still be saved. With **Video** and **Sound**, "Now" shows the name of the file.
- **Tell me when** depends on the type:

| Show as | Rules, the usual one first |
|---|---|
| Text | as today |
| Picture | it's a different picture; it disappears or comes back |
| Video, Sound | it's another file; it disappears or comes back |

- Changing the type starts the value over, without an alert. **Existing watches stay Text.** To change one, the user edits it and
  chooses the type. That works without fetching first, and the suggestion isn't applied by itself there.
- If a later answer has no address in this place, that's "not found" for a value that isn't empty, and as today for one that is.

## 2. Pictures
- **At each check** the app downloads the picture at the address that the answer has now, also if the address is the same, because sites
  put new pictures at old addresses.
- **It's a different picture** compares what can be seen, as for web pages: another size, quality or format doesn't count. A different
  one is believed when it's still there after fetching once more, 4 seconds later.
- **What's kept** is a copy as JPEG, at most 1600 pixels on each side, without hidden data such as places. Transparent parts become
  white, and of an animation the first picture counts. The latest one stays. Older ones go after 90 days, or what's set in Settings.
- **Limits:** 10 MB, 40 million pixels, and 30 seconds for each. All pictures of a check together get 60 seconds.
- **If it doesn't load,** or isn't a picture, that's the problem `The picture in "Avatar" didn't load`, never a change. The other values
  are still compared, and the last picture stays on the screen.
- **Harmful files:** a picture is unpacked in the fetcher's container, which has no access to the database and nothing worth
  stealing. Only the finished JPEG gets out, and its size is checked again before it's kept. Each is unpacked in a process of its own, one at
  a time, with a limit for memory and time. A file that breaks these limits ends only this process. It's a problem of this
  picture, and other checks and players don't notice. The container's own memory limit has to have room for the largest allowed one.

## 3. Video and sound
**It's another file** compares addresses:
- If the path ends like a media file, only the path counts, without the name of the server and what follows the `?`.
- Otherwise the whole address counts, because the file may be named after the `?`, such as `/download?id=5&expires=…&sig=…`. Parameters
  that are known to be a signature or an expiry date are left out: expires, expiry, exp, signature, sig, token, hash, hmac, policy,
  key-pair-id, timestamp, nonce, and everything that starts with `x-amz-`, `x-goog-` or `_nc_`.

A site that signs its addresses in another way, and has no media ending, can't be told from one with new files. So for an address without
such an ending, the form says below the rule: "If this address is new each time, you'll hear about it at every check. Then choose
"it disappears or comes back"."

**On the watch's page** there's a box with a play button. Nothing is loaded before the user presses it. Then the browser's own player
appears and starts.

**Playing through the app:**
- The player asks the app for "the video of this value", never for an address. The app takes the address from the last check. So it can't
  be used to fetch something else. Like everything in the app, it needs a sign-in.
- The app passes on what arrives, piece by piece, and stores nothing. Jumping forward works if the site allows it.
- The request goes out through the fetcher, with its rules: no key, no cookies, at most 5 redirects, and the app's own addresses are
  refused.
- Only video and sound are passed on. The kind that the site states counts. If it states none, or a general one, the end of the path does.
  A web page or script is never passed on.
- **It ends** when the user closes the page, or when the site sends nothing for 30 seconds. A paused player is held for 10 minutes. After
  that, playing goes on where it was if the site allows jumping, and from the start if it doesn't. That isn't shown as a problem.
- **One at a time on a page:** starting a second one stops the first, which has its play button again. In all, 4 can play at the same
  time, for example on several devices. The next one says "Four are playing already. Close one first."
- There's no limit for length or size.

**If it can't be played:** "This video can't be played. Its address may have expired." and **Check now**, which gets a new address. For a
paused watch, **Resume** instead. The same when the browser doesn't know the format, with "Your browser can't play this kind of video."

## 4. The rest of the app
- **The watch's page** shows the picture, up to 320 pixels high; a tap opens it in full. Below it and below a player: **Show the address**,
  which opens the full address as text with a link to it.
- **Cards:** if the first value (or the one that changed) is a picture, the card has a small picture in place of the text, 44 pixels high.
  For video and sound it has the name of the file.
- **A change** of a picture: "Avatar is different", with the pictures before and after, as for web pages. Of a video: "Latest video is
  another file", with the names of both files, and no player. Without a media ending, the shortened addresses are shown.
- **AI** isn't asked about media, and never gets pictures or addresses of them. These changes always alert, as pictures do today.
- **Duplicate** copies the type. The copy gets its own first picture.
- **Logs** have no addresses of media.
- **Backups** have the pictures, as today. Video and sound aren't stored anywhere.

## 5. How the parts talk
- The fetcher gets two more tasks: a picture as JPEG, and passing on a video piece by piece, without holding it in memory.
- Today only the checker can reach the fetcher. For playing, the app's API has to reach it as well. Nothing else changes about who can
  reach what: the fetcher still can't reach the database, and still refuses the app's own addresses, now also the API's on their
  shared network. The browser that opens web pages reaches neither.
- PRD, README and checklist describe the type, playing, and the new connection.

## How we'll know it works
Against the test site:
1. An avatar whose address is signed anew at each check, on another server name: no alert in five checks. Then another picture at a similar
   address, and another one at the same address: one alert each.
2. PNG, WebP, GIF, AVIF and JPEG, one with transparency and one that is turned by its hidden data, are shown right.
3. A picture that's gone, too large, slow, a web page, or damaged, and a small file that unpacks to a huge one: a problem, no change, and
   the other values are still compared. Meanwhile a video plays on, and another watch is checked. The largest allowed picture is shown.
4. A site that forbids showing its files elsewhere: the picture is shown, and the video plays.
5. Playing: starting, jumping forward, closing (the request to the site ends), an expired address, a redirect to the database, a web page
   that says it's a video, a pause of more than 10 minutes, a second player on the page, and a fifth one. Without a sign-in: refused.
6. The key of the API never arrives at the media's site, also if that's the same site.
7. A video of 200 MB plays while the fetcher's memory stays below 200 MB.
8. With the web browser container stopped, all of this still works.
9. Every new screen at every size, in light and dark, by keyboard and screen reader. The play button and player have names.
10. All of today's tests pass, and an update leaves existing watches as they are.

## Approaches
**The type:** the app suggests and the user can change it (chosen); always the user, which is one more thing to do for each value; or
always the app, which can be wrong with no way out.

**Pictures:** a copy, downloaded at each check. The address itself can't be shown, because it expires, can be refused, and says nothing
about whether the picture is new.

**Playing video and sound**
1. **Through the app (chosen by the product owner).** Works with sites that refuse others, stores nothing. The traffic goes through the
   server, and an expired address doesn't play until the next check.
2. Straight from the site. The least work, but likely to fail with sites like the one in the example, and the app's own protection
   would have to be loosened.
3. A copy of each file. Plays later too, also from older changes, but the disk and the backups grow.

## Left to the builder
Names in the code, how it's stored, the library that unpacks pictures, how the API reaches the fetcher, and how the player is given its
address. Each installation of the tests may get one more network. Docker has room for about 30 in all.

## Calls made by the builder
The product owner hasn't been asked about these: the lists of endings and names; relative addresses; what counts as another file; the
limits, also for paused and simultaneous players; no key for pictures, even on the same site; "it looks different" isn't offered; the small picture on cards; the two file names for
a changed video; a value whose type is changed starts over.
