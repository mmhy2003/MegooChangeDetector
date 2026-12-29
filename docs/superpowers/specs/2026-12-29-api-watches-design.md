# Watching an API: design

Date: 29 December 2026. Size: a project. Backend, frontend, a new container, and tests.

## Why
The product owner wants a feature "fetch", which gets values from API endpoints without the browser. We take it to be for exact
values and light, quick checks. (That's our reading. They didn't object to it.)

Today, the address of an API can only be watched as one block of text. The browser shows the whole answer as a single element, so
there's nothing in it to choose. "Quickly, without scripts" uses the browser too.

They chose from mockups: a switch "Web page | API" at the top of "New watch", and values shown in the shape of the answer. Their
APIs need a fixed key or token. A small container of its own does the fetching.

## Goals
- Choose single values from an API's answer by ticking them, without learning a path language.
- Keep keys as safe as passwords: encrypted, never shown again, and never sent to another site.
- Work while the browser is busy or has stopped.
- Everything after a check works as it does for pages: rules, alerts, AI's judgement, history, cards and problems.
- Keep the database and the app's other containers out of reach of whatever address is watched.

## What would make it a failure even if it works
- A new order at the top of a list is reported as a change of another one.
- An error message in JSON, or a half-empty answer, is reported as a change.
- A key turns up in a log, an alert, a screen, an AI request, or at another site after a redirect.
- Existing watches behave differently.

## Not part of this
- Tokens that expire and have to be renewed by signing in, and the app's saved logins.
- Answers in other forms than JSON, such as XML, RSS or CSV.
- Putting together an answer that comes in several pages. Only the one that the address gives is read.
- AI that finds the values. It still judges changes by "What matters to you".
- Typing a path (JSONPath), graphs, client certificates, proxies, and passing Cloudflare's check.
- Methods other than GET and POST.

## 1. New watch

```
[ Web page | API ]
Address       [api.example.com/orders     ] [Fetch]
> Request options
    Method            [GET v]
    Headers           [Authorization] [•••••••• Saved]
    Address parameters
    Text to send      (POST only)
```

**The switch.** "Web page" is chosen at first, and that side stays as it is today. The address is kept when switching. Only what
was chosen on the side that's showing is saved. A saved watch stays what it is, so there's no switch when editing.

**If it's the other kind.** Neither happens by itself; the user presses the button, which switches and loads.
- Under "Web page", an address that answers with JSON: "This address gives data, not a page." and **Switch to API**. It can still be
  watched as a page, as today.
- Under "API", an address that answers with HTML: "This is a web page." and **Switch to Web page**.

**Request options** are closed at first. They open by themselves when the API refuses the request.
- **Method:** GET or POST. Next to POST: "Only for requests that ask for something. It's sent again at every check."
- **Headers and address parameters:** a name and a value each, 20 in all. The parameters are for APIs that want the key in the
  address (`?api_key=…`). All these values are secret, whatever their name is.
- **Text to send:** up to 10,000 characters, for POST. It isn't secret and is shown when editing. A hint says that keys belong into
  the headers. It's sent as `application/json` unless a header says otherwise.
- The app sends `Accept: application/json` and `User-Agent: Change Detector`, unless the user sets these headers.
- Headers that the connection itself needs (Host, Content-Length, Transfer-Encoding, Connection and the like) aren't accepted, and
  neither are line breaks in names or values.
- If there's a secret value and the address is `http://`: "This connection isn't encrypted. Others on the way can read the key."
  It's only a hint, because it's normal in a home network.
- If the typed address has a parameter that looks like a key (its name has key, token, secret, password or signature in it), the app
  offers to move it to the address parameters, where it's hidden.

**There's no Login, no "How to load the page", no steps, no "Find it" and no selector** on this side. "What matters to you", and
the schedule, alerts, tags, name and AI under "More options", are the same. Without a name, the watch is called after the site.

**If fetching fails,** the screen says why (section 5), and below that shows up to 500 characters of what the API answered, because
APIs explain their errors there. This text is shown here only, not kept with the watch and not used in alerts.

## 2. Choosing values
After fetching, choosing opens on a screen of its own, as it does for a page, with **Done** at the end.

```
[Search names and values              ]
  status   "open"                   [ ]
  total    1249.50                  [x]
v orders   list of 24               [ ]
  v 1      4 values                 [ ]
      id     4821                   [ ]
      state  "shipped"              [x]
  > 2      4 values                 [ ]
```

- Every row can be ticked: a value, a list, a group (what JSON calls an object), or "Everything" at the top.
- The first level is open, and so is the first entry of each list in it. The rest opens with a tap. Long lists show 50 entries and
  "Show more". A long value is cut to one line, and can be opened.
- Search looks in names and values, and opens the places where it finds something.
- Values look as the API writes them. A large number keeps all its digits on the way to the screen.
- A tree works by keyboard and with a screen reader, which hears a row's name, value and whether it's ticked. At 280 pixels nothing
  scrolls sideways: deep levels stop moving further in, and show their path instead.
- At most 20 values in one watch, as for pages.

## 3. What is known about a chosen value

**Which entry of a list.** For a value inside a list, the user chooses how the entry is found:
- **The one with id 4821, wherever it is.** This is offered when all entries of the list are groups with the same name in them, and its
  value is a different text or number in each. Of several, names that say so come first: id, uuid, key, slug, sku, code or number, then
  names ending in "id", then name and title. Up to three are offered, and the best one is chosen already.
- **Always the first one,** or the second, and so on. This is always offered, and chosen if nothing else fits.

A list inside a list asks this for each. If two entries have that id at a later check, it isn't certain which one is meant, and that's
the problem "Can't find", also with "May disappear".

**When an entry is new.** For a list with "something new is added" or "a word appears in it", the user sees the same kind of choice: "An
entry is new when its **id** is new" or "when anything in it is new". The app proposes a name by the rules above. For a list with a
single entry, only id, uuid and key count as sure. An empty list has nothing to choose from: then the first check that finds
entries reports them, and settles the name. Once settled, it only changes when the user edits it.

**Its name** is the name in the answer, with the entry before it: "orders 4821, state". The user can change it.

**Tell me when.** The rules are today's, with their behaviour. These are offered, the usual one first:

| It is | Rules |
|---|---|
| A text | it changes, contains, no longer contains, disappears or comes back |
| A number, or a text with a number | it changes, falls below, rises above, disappears or comes back (and for a text, those of a text) |
| True or false | it changes, becomes true, becomes false, disappears or comes back |
| A list | something new is added, a word appears in it, anything in it changes, disappears or comes back |
| A group, or everything | anything in it changes, contains, no longer contains, disappears or comes back |
| Empty (`null` or "") | those of a text and of a number |

"Becomes true" alerts when it's true and wasn't at the last check. Rules about pictures and looks aren't offered.

## 4. What counts as a change
- **Numbers** are compared by their value. From 1249.50 to 1249.5 is no change, and 1e3 is 1000. In a JSON number a point always
  stands before decimals, so nobody has to guess.
- **The order of names** in a group is no change. The order of entries is one, for "anything in it changes".
- **`null`** is empty, like a text with nothing in it. A missing name is something else: not found.
- **Something new is added.** With an id (section 3), an entry is new when its id is new, and not when something else about it changes.
  Without one, it's new when no entry looked like it before. So is a single entry that lacks the id, or shares it with another one.
  As for pages, an entry that comes back isn't new.
- **A word appears in it.** It alerts when an entry has the word and is new, or is known by its id and didn't have the word before.
- **As text,** in alerts, history and for AI, a list has one line per entry and a group one line per value, such as
  `id: 4821, state: shipped`. As for pages, the first 200,000 characters are compared.
- **It disappears or comes back.** `null` and a missing name both count as "not there".
- **Gone or not found.** Something is gone for certain only if the place it was in is still there. That's the group around it, or for an
  entry and everything in it, the list. So when order 4821 leaves the list, its state is gone. When the list is missing too, that's the
  problem "Can't find".
- **What a value that's gone means** depends on the rule, as for pages. "It disappears" alerts. With "May disappear" it counts as empty.
  Otherwise it's the problem "Can't find", which here says that the entry isn't in the list any more, and that "May disappear" helps if
  that's normal.

**Look twice.** If something is missing, gone or empty that wasn't, it's fetched once more after 4 seconds, before the app believes
it. With POST too.

**Never a change,** whatever the rules and "May disappear" say:
- an answer with an error status, one that isn't JSON, and one that's cut off
- **an error with status 200:** the answer has a filled `error` or `errors` at the top, and the last good one hadn't. This doesn't count
  if the user has chosen exactly that value
- **an answer of another shape:** a list instead of a group or the other way round, or a group that has none of the names at the top
  that the last good one had.

An API that reports errors in a way of its own, such as `status: "error"` with everything else in place, can't be told from a change.

An edit of the address, method, a header, a parameter or the text to send starts all values over, without an alert.

## 5. Problems
They work as they do for pages: never a change, an alert after three failed checks in a row, cleared by the next good check.

| When | Title | Advice says |
|---|---|---|
| 401, 403 | The API refuses the request (401) | Check the key in the request options |
| 429 | The API gets too many requests | Check less often |
| 404, 410 | There's nothing at this address | Check the address, and edit the watch |
| 3xx that leads nowhere, or other 4xx | The API doesn't accept the request (400) | Check the method, headers and text to send |
| 5xx | The site has a problem (503) | As today |
| No answer, or none in 30 seconds | As today, with words about the API instead of the page | |
| An error with status 200 | The API answers with an error | It's tried again at the next check |
| Another shape | The answer looks completely different | Fetch it again, and choose the values again |
| Not JSON | The answer isn't JSON | Is it a web page? Then add it as one |
| More than 2 MB, unpacked, or more than 100 levels deep | The answer is too large | Many APIs can be asked for less |
| Cloudflare's check | Cloudflare asks for a check | This API only answers browsers |
| A value isn't found | Can't find "total" | The answer has changed. Choose the value again |
| A secret can't be opened, such as after a restore with another key | The saved key can't be read | Enter it again |
| The address is the app's own | This address belongs to the app itself | It can't be watched |
| The helper doesn't answer | The app's helper for APIs isn't answering | It's tried again in 5 minutes. As for FlareSolverr |

"Choose the value again" opens the watch, fetches, and opens choosing for that value, as "Pick it again" does for a page.

## 6. Keys
- Values of headers and address parameters are encrypted in the database like passwords, and never sent to the app's screens.
  When editing, they show as "Saved", with **Replace** and **Remove**.
- **They belong to the site they were entered for** (scheme, name and port). If the address is changed to another site, they have to be
  entered again. From `http` to `https` of the same name is fine. Nothing changes about the passwords of logins.
- **Redirects:** up to 5. As soon as one leads to another site, or from `https` to `http`, secret values and the text to send aren't sent
  on. A secret parameter isn't added to the new address either.
- Addresses are shown without the secret parameters: on screens, in alerts and in problems.
- Logs have no addresses, headers, parameters, sent texts or answers of API watches.
- Fetching while choosing needs the values as well. They're kept encrypted with that attempt, and deleted with it after a day.
- "Duplicate" copies them, on the server.
- AI gets the texts of changes, as today, and never the request.
- **An answer that repeats a key:** as soon as it arrives, secret values of 8 characters or more in it are replaced by dots, so before
  anything is shown, compared or kept. For a header such as `Bearer abc…`, that goes for the key by itself, too. Shorter ones stay,
  because dots for every "2" would spoil the values. So do those of Accept, Accept-Language, Content-Type and User-Agent.

## 7. The helper
A new container `fetcher`. The checker sends it one request; it fetches, and gives back the status, the kind of answer and the answer.

- It keeps nothing and has no secrets of its own: no database address, no keys, no files to write to.
- It's on a network of its own with the checker only. It can reach the internet and the home network, and it can't reach the
  database, the API, the browser, FlareSolverr or the AI container. No port is open to the outside.
- **It refuses the app's own addresses** all the same, because in Coolify's normal mode all containers share one network. These are the
  addresses that the names of the app's containers lead to, the helper itself, `localhost`, and link-local addresses such as
  169.254.169.254, where rented servers keep their own secrets. It checks each redirect, and connects to exactly the address
  that it has checked, so that a name can't lead elsewhere a moment later. Addresses in the home network are allowed, as for pages.
  The names are those by which the app's containers find each other, such as `db`. They work in every mode, or the app itself
  wouldn't. A test makes sure that none is left out. Nothing else is made for Coolify here.
- It stops reading at the size limit and at the time limit, and counts after unpacking.
- It has a memory limit, and restarts by itself.

**Its own line.** Checks and first fetches of APIs don't wait behind pages: up to 4 run at the same time, besides the 2 pages. When the
browser has stopped, they go on. (At `make up`, everything still starts together.)

The schedule is the same: every hour at first, every 5 minutes at most.

## 8. The rest of the app
- **Cards and lists** need nothing new.
- **The watch's page** says "Fetched directly, without the browser." and the method, if it's POST. It has no screenshot, no steps and no
  login. "Open page" is there only for a GET without secret values, and is called "Open address".
- **A change** shows before and after, without pictures.
- **Pause, check now, duplicate, tags, many at once, search** work as for pages.
- **Existing watches** are web pages and stay as they are. That includes those that watch a JSON address as text.
- **PRD, README and checklist:** API watches leave the "Later" list. The new container, its network and the keys are described. The
  README says that these keys, too, have to be entered again after a restore without the encryption key.

## How we'll know it works
Against a pretend API on the test site:
1. An open API and one with a key in a header, in an address parameter, and with POST: choose values, start watching, get an alert.
2. A new entry goes to the top of a list. The watched entry 4821 has no change, and "something new is added" tells about one entry.
3. An entry's state changes. "Something new is added" stays quiet.
4. An error in JSON with status 200 (also for "Everything", and with "May disappear"), a 401, HTML, half an answer and too much of it are problems and never changes.
5. A redirect to another site gets no key. A redirect to the database, the API or 169.254.169.254 is refused, with all containers on one
   network too (a setup of our own for the test).
6. After all this, no key is in any log, answer of the app's API, alert or question to AI.
7. With the browser stopped, an API watch is checked and alerts.
8. All new screens are right at every size that's tested today, in light and dark, by keyboard and with a screen reader.
9. All of today's tests pass.

## Approaches
**Where the fetching happens**
1. **A small container of its own (chosen by the product owner).** Works without the browser, and the database is out of reach by
   design. One more container. AI requests are handled this way already.
2. In the checker. No new container, but the checker is connected to the database, and only our own address checks would protect it.
3. Through the browser's container, without opening a page. No new container and the database is out of reach, but these watches stop
   when the browser does.

**Where it starts:** a switch at the top (chosen), or one field and the app notices. With the second, a key has no place until the
first try has failed.

**Choosing:** in the shape of the answer (chosen), or a flat list. A flat list has about 100 rows for 24 orders, and no place to tick
the list itself.

## Left to the builder
How it's stored, the names in the code, the language and library of the helper, how the checker and the helper talk, and how the tree is
sent to the screen. The new network counts: Docker has room for about 30 in all, and the tests run several installations at once.

## Calls made by the builder
Marked here, because the product owner hasn't been asked: all header values are secret; address parameters for keys; keys stay with
their site; numbers compared by value; `null` is empty; new entries recognised by their id; "becomes true"; how an error with
status 200 is recognised; an entry that leaves the list is a problem unless "May disappear" is ticked; dots for repeated keys; the part of
the answer shown after an error; the limits (2 MB, 30 seconds, 5 redirects, 20 values, 4 at once); a saved watch can't switch its kind.
