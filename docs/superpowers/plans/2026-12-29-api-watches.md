# Watching an API Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A watch can fetch an API's JSON answer without the browser, with a fixed key, and watch values that were ticked in it.

**Architecture:** A new container `fetcher` makes the requests and knows nothing else. In the backend, `app/fetching/` holds the request with its sealed values, the client of that container, reading the answer, and two kinds of jobs in a line of their own. Their readings go through today's `decide` and today's saving, so rules, changes, alerts and AI stay as they are. In the frontend, "New watch" gets a switch, and `components/fetching/` has the form and the tree.

**Tech Stack:** What's there: FastAPI, SQLAlchemy, Alembic, aiohttp 3.14 (in `backend/uv.lock` already, now a dependency of its own), Next.js 16.5, Tailwind 4, Vitest, Playwright. The helper: Python 3.13 and aiohttp only.

**Spec:** `docs/superpowers/specs/2026-12-29-api-watches-design.md`

## Global Constraints

- Work on the branch `api-watches`. Nothing is pushed or merged unless the product owner says so. The repository is public: only example addresses and pretend keys.
- **Limits:** 2 MB (2,000,000 bytes) after unpacking, 30 seconds, 5 redirects, 100 levels, 20 values per watch, 20 headers and parameters in all, 10,000 characters to send, 200,000 characters compared, 4 at the same time, 4 seconds before looking twice.
- **Secret values** (all header and parameter values) are sealed with `app/vault.py`, never in a log, an error, a `repr`, an answer of the app's API, an alert or a question to AI. They stay with their site: scheme, name and port, where `http` to `https` of the same name is fine.
- Existing watches, and everything about web pages, behave as before. All of today's tests stay green without being changed, except where a task names them.
- Words for the user are plain sentences. Problem titles as in section 5 of the spec.
- Every screen: no sideways scrolling, 44 px targets, WCAG AA, by keyboard and screen reader, at 280 to 1280 px, light and dark, with text twice as large on phones.
- `scripts/test.sh <groups>` runs tests, two e2e groups at a time. An e2e installation has six networks now.

## Review Focus

1. **Characters that can't be saved** in an answer (`\u0000`, half an emoji, a BOM at the start): it's read, and saved without them. (Task 3)
2. **Numbers and names that JavaScript changes:** `9007199254740993`, `1249.50`, and a group with the names `"10"`, `"2"` and `"__proto__"`. They arrive on the screen as written, in their order, and the right value is watched. (Tasks 3 and 8)
3. **Editing only the schedule or a rule** of a watch with a saved key: the key stays, nothing has to be typed, and no value starts over. (Tasks 5 and 10)
4. **A password in the address** (`https://name:password@…`): it's refused with a hint to use a header, or it would be shown everywhere. (Task 5)
5. **A list of 5,000 entries on a phone:** choosing opens and searches without freezing. (Tasks 8 and 10)

## File Structure

| File | Is responsible for |
|---|---|
| `fetcher/server.py` | One request, its redirects, what may be reached |
| `testsite/testsite/apis.py` | A pretend API for the tests |
| `backend/app/fetching/request.py` | What is sent: schema, sealing, which site it belongs to |
| `backend/app/fetching/client.py` | Asking the helper, and which problem an answer is |
| `backend/app/fetching/answer.py` | From bytes to values: parsing, dots, shape, errors with status 200 |
| `backend/app/fetching/values.py` | Finding a value, its text, its digest, the entries of a list |
| `backend/app/fetching/looks.py`, `routes.py`, `models.py` | Fetching while the user chooses |
| `backend/app/fetching/checks.py` | Checks of API watches |
| `backend/app/checks/saving.py` | What `run.py` does after a check today, for both kinds |
| `frontend/src/lib/answer.ts` | The answer as rows, paths, names, which rules fit |
| `frontend/src/components/more-options.tsx`, `wish-field.tsx` | Parts of today's `watch-form.tsx` that both forms use |
| `frontend/src/components/fetching/*` | Switch, request options, the form, choosing, one chosen value |

---

### Task 1: The helper

**Files:**
- Create: `fetcher/{Dockerfile,pyproject.toml,uv.lock,server.py}`, `fetcher/tests/{conftest,test_server}.py`, `testsite/testsite/apis.py`, `testsite/tests/test_apis.py`
- Modify: `testsite/testsite/{app,store}.py`, `compose.yaml`, `compose.test.yaml`, `compose.e2e.yaml`, `scripts/test.sh`

**Interfaces:**
- Produces: `POST http://fetcher:8500/fetch` with
  `{"url", "method", "headers": [[name, value]], "params": [[name, value]], "body": str | null}`. It answers
  `{"status": int, "type": str, "charset": str | null, "challenge": bool, "body": base64}` or `{"error": code, "detail": str}` with the codes `own_address`, `no_answer`, `too_slow`, `too_large`, `not_accepted`. `GET /health`.
- Produces, test site: `/api-of/{name}`, set by `POST /control/api {"name", "steps": [{"json", "text", "status", "headers", "delay"}]}` (one after another, the last again and again; `text` is sent instead of `json`), and `GET /control/api/{name}` with what was asked: `[{"method", "headers", "query", "body"}]`.

- [ ] **Step 1: The pretend API,** with `test_apis.py`: steps follow each other, and what was asked is written down. Run `scripts/test.sh testsite`. Expected: passed.

- [ ] **Step 2: Write the helper's tests** in `fetcher/tests/test_server.py`

They run the real server as `ai/tests/conftest.py` does. In `compose.test.yaml`, `fetcher-tests` shares one network without the internet with a test site that has the aliases `testsite`, `other.testsite`, `db` and `api`. That's what Coolify's normal mode looks like. Since the test site can't both be the app's own `db` and be allowed, two containers: `api-site` (`testsite`, `other.testsite`) and `own-site` (`db`, `api`).

| Test | Asserts |
|---|---|
| `test_get`, `test_post` | method, headers, added parameters (after those in the address) and body arrive; `Accept: application/json`, `User-Agent: Change Detector` and, with a body, `Content-Type: application/json` unless given in any case of letters |
| `test_status_is_passed_on` | 401 with its body, no error |
| `test_refuses` with `http://db:8000/`, the IP address of `db`, `http://localhost:8500/health`, `http://127.0.0.1:8500`, `http://[::1]:8500`, `http://[::ffff:127.0.0.1]:8500`, `http://0.0.0.0:8500`, `http://169.254.169.254/latest`, the server's own IP address, `http://2130706433:8500` | `own_address` (`no_answer` for the last one, which aiohttp refuses by itself), and `own-site` was never asked |
| `test_refuses_a_redirect_there` | the same, from a 302 of `testsite` |
| `test_connects_to_what_was_checked` | a resolver that says `testsite` at first and `own-site` after that: only `testsite` is asked |
| `test_redirect_within_the_site` | 302: headers and parameters go along; POST becomes GET with 301, 302 and 303, and stays with its body with 307 and 308 |
| `test_redirect_to_another_site` | to `other.testsite`: only Accept and User-Agent, no parameters, no body, and a parameter in the new address whose value is a secret one is taken out; back to `testsite` after that: still nothing |
| `test_too_many_redirects`, `test_redirect_to_nowhere` | `not_accepted` with the status |
| `test_too_large`, `test_a_small_file_that_unpacks_to_a_large_one` | `too_large`; for 100 MB of zeros as gzip the server's memory stays below 200 MB |
| `test_too_slow` with one that never answers and one that sends a byte per second | `too_slow` (`LIMIT` from the environment, 1 s) |
| `test_cloudflare` | `cf-mitigated: challenge` gives `challenge: true` |
| `test_says_nothing` | after all kinds of failures, the output has no address, header, value or body |

- [ ] **Step 3: Run them.** `run_fetcher` in `scripts/test.sh` as `run_ai`, and the group in the list. Run `scripts/test.sh fetcher`. Expected: FAILED, there's no server.

- [ ] **Step 4: Write `server.py`**

- aiohttp's own redirects are off; the loop is ours. One `ClientSession` per request with `DummyCookieJar`, `trust_env=False`, `use_dns_cache=False` and a total timeout of 30 s around everything.
- What may be reached: `forbidden(ip) -> bool` for loopback, link-local, unspecified, multicast, the server's own addresses, and those that `OWN_NAMES = ("ai", "api", "browser", "caddy", "checker", "db", "fetcher", "flaresolverr", "frontend")` lead to (looked up at most every 30 s; a name that isn't known is fine). IPv4 inside IPv6 is unwrapped first.
- **A resolver of our own** (`AbstractResolver`) looks a name up and gives only allowed addresses, so aiohttp connects to exactly what was checked. If none is left: `own_address`. aiohttp doesn't ask the resolver for literal IP addresses, so those are checked before each hop.
- Only gzip and deflate are asked for. The body is read with `iter_chunked` and counted after unpacking.
- A certificate that isn't valid is `no_answer` with the detail `certificate`.
- Errors are printed by their type, never with their message.

- [ ] **Step 5: Run them.** Expected: `== fetcher: passed`.

- [ ] **Step 6: Into the app.** `compose.yaml`: service `fetcher` like `ai` (`init`, `read_only`, no environment, no volumes, health check on 8500, `mem_limit: 256mb`), on the new network `fetch` with the checker only. In `compose.e2e.yaml` the test site joins `fetch`. In `run_e2e`'s check of the configuration: `fetch` has `checker,fetcher`; the fetcher is on `fetch` only, without `environment` and `volumes`, and read-only; `OWN_NAMES`, read from `server.py` with a regular expression, is the sorted list of all services. The comment about networks says six.

Run: `scripts/test.sh e2e fetcher testsite`. Expected: all passed.

- [ ] **Step 7: Commit** "Fetch in a container of its own".

---

### Task 2: What is sent, and what went wrong

**Files:**
- Create: `backend/app/fetching/{__init__,request,client}.py`
- Modify: `backend/app/checks/problems.py`, `backend/app/config.py` (`fetcher_address: str = "http://fetcher:8500"`), `backend/pyproject.toml` and `uv.lock` (`aiohttp>=3.14,<4`)
- Test: `backend/tests/fetching/{test_request,test_client}.py`, `backend/tests/checks/test_problems.py`

**Interfaces:**
- Consumes: the helper's address and answers from Task 1.
- Produces, `request.py`:
  - `class Pair(BaseModel)`: `name: str`, `value: str | None` (`None`: the one that is saved)
  - `class RequestIn(BaseModel)`: `method: Literal["GET", "POST"] = "GET"`, `body: str = ""`, `headers: list[Pair] = []`, `params: list[Pair] = []`
  - `@dataclass ApiRequest`: `url, method, body, headers: list[tuple[str, str]], params: list[tuple[str, str]]`, with a `repr` of only `ApiRequest(…)`, and `secrets -> list[str]`
  - `same_site(old: str, new: str) -> bool`
  - `to_save(new: RequestIn, saved: "Saved | None") -> Saved`, where `@dataclass Saved`: `request: dict` (`{"method", "body", "headers": [names], "params": [names]}`) and `values: bytes | None` (sealed)
  - `open_saved(url: str, saved: Saved) -> ApiRequest`, which raises `PageError("key_unreadable")`
- Produces, `client.py`: `class Fetcher(address: str)` with `async fetch(request: ApiRequest) -> Raw`; `@dataclass Raw`: `body: bytes, charset: str | None`; `class ApiError(PageError)` with `excerpt: str = ""` and `is_page: bool = False`.

- [ ] **Step 1: Write the tests**

```python
def test_only_names_are_readable():
    saved = to_save(RequestIn(headers=[Pair(name="Authorization", value="Bearer abc")]), None)
    assert saved.request == {"method": "GET", "body": "", "headers": ["Authorization"], "params": []}
    assert b"abc" not in saved.values
    assert open_saved("https://a.example/", saved).headers == [("Authorization", "Bearer abc")]
    assert "abc" not in repr(open_saved("https://a.example/", saved))

def test_a_value_that_is_not_sent_again_stays():  # by its name, in any order; an unknown one is AppError "secret_missing"
```

`test_same_site`: `https://a.example/x` and `https://a.example:443/y` yes; `http://a.example` to `https://a.example` yes, the other way round no; another name, another port, a subdomain no.
`test_what_is_not_accepted` (422): Host, `content-length`, Transfer-Encoding, Connection, Keep-Alive, Upgrade, TE, Trailer, Proxy-Authorization, Expect as `header_not_allowed`; an empty name, a space, a colon or an umlaut in a header's name, a line break in a value as `unusable_header`; 21 in all as `too_many_values`; a value over 8,000 characters; a body over 10,000; the same header twice.
`test_client`, against a small aiohttp server that plays the helper: status and code become problems as in this table, `excerpt` has at most 500 characters, and `is_page` is true for `text/html`. A helper that isn't there, hangs or answers nonsense is `fetcher_down`.

| From the helper | Code | Title |
|---|---|---|
| 401, 403 | `api_refused` | The API refuses the request ({detail}) |
| 429 | `api_too_often` | The API gets too many requests |
| 404, 410 | `api_not_there` | There's nothing at this address |
| other 4xx, `not_accepted` | `api_not_accepted` | The API doesn't accept the request ({detail}) |
| 5xx | `site_error` | as today |
| `no_answer` | `no_answer` | as today |
| `too_slow` | `api_too_slow` | The API takes too long to answer |
| not JSON (Task 3) | `not_json` | The answer isn't JSON |
| `too_large` | `answer_too_large` | The answer is too large |
| challenge | `api_cloudflare` | Cloudflare asks for a check |
| `own_address` | `own_address` | This address belongs to the app itself |
| helper gone | `fetcher_down` | The app's helper for APIs isn't answering |
| (Task 3) | `api_error` | The API answers with an error |
| (Task 3) | `another_shape` | The answer looks completely different |
| (Task 4) | `value_missing` | Can't find “{detail}” |
| (Task 4) | `entry_missing` | “{detail}” isn't in the list any more |
| `open_saved` | `key_unreadable` | The saved key can't be read |

The advice says what the spec's table says. For `entry_missing`: "If that's normal, tick “May disappear” for it. Or choose another value." For the detail `certificate`: "Its certificate isn't valid."

- [ ] **Step 2: Run them.** `scripts/test.sh backend`. Expected: FAILED, no module `app.fetching`.
- [ ] **Step 3: Implement.** Everything goes through `seal(json.dumps([values…]))`, headers first.
- [ ] **Step 4: Run them.** Expected: `== backend: passed`.
- [ ] **Step 5: Commit** "Know what to send to an API, and what went wrong".

---

### Task 3: Reading an answer

**Files:**
- Create: `backend/app/fetching/{answer,values}.py`
- Test: `backend/tests/fetching/{test_answer,test_values}.py`

**Interfaces:**
- Consumes: `Raw`, `ApiError`.
- Produces, `answer.py`:
  - `class Num(str)`: a number as the API wrote it. `type Value = str | Num | bool | None | list[Value] | dict[str, Value]`
  - `parse(raw: Raw, secrets: Sequence[str]) -> Value`, raises `ApiError("not_json" | "answer_too_large")`
  - `hidden(text: str, secrets: Sequence[str]) -> str`, for excerpts
  - `shape_of(value) -> dict` (`{"kind": "list" | "group" | "value", "names": [at most 200], "error": bool}`), and `trouble_with(value, last: dict | None, chosen: Sequence[Path]) -> str | None` (`"api_error"`, `"another_shape"` or None)
  - `for_screen(value) -> Json`: a text is a string; a number `{"n": "1249.50"}`; a text with exactly one number `{"t": text, "number": {"value", "other", "point"}}` as in `pages/elements.py`; a list `{"l": […], "ids": […]}`; a group `{"g": [[name, value], …]}`
- Produces, `values.py`:
  - `type Path = list[dict]`, of `{"name": "orders"}`, `{"at": 0}` and `{"by": "id", "is": "4821"}`. `[]` is everything
  - `find(answer: Value, path: Path) -> Found`; `@dataclass Found`: `value: Value`, `there: bool`, `certain: bool` (what it was in is still there), `left_a_list: bool`
  - `text_of(value) -> str`, `digest(value) -> str`, `ids_of(entries: list) -> list[str]`, `sure_id_of(entries: list) -> str | None`, `entries_of(value: list, by: str) -> tuple[Entry, ...]`
  - `@dataclass(frozen=True) Entry`: `mark: str`, `text: str`. It lives in `pages/reading.py`, next to `Reading`, which uses it in Task 4

- [ ] **Step 1: Write the tests**

```python
@pytest.mark.parametrize(("written", "text"), [
    ("1249.50", "1249.50"), ("9007199254740993", "9007199254740993"), ("1e3", "1000"), ("-2.5E-3", "-0.0025"),
    ("true", "true"), ("null", ""), ('"a\\u0000b\\ud83d"', "ab"), ('{"b": 1, "a": {"c": [1, "x"]}}', "b: 1\na: (c: [1, x])"),
    ('[{"id": 4821, "state": "shipped"}, 7]', "id: 4821, state: shipped\n7"), ("1e999999", "1e999999"),
])
def test_text(written, text):
    assert text_of(parse(Raw(written.encode(), None), [])) == text

def test_digest_ignores_what_is_no_change():
    assert digest(of('{"a": 1249.50, "b": 1e3}')) == digest(of('{"b": 1000, "a": 1249.5}'))
    assert digest(of("[1, 2]")) != digest(of("[2, 1]"))
    assert len({digest(of(v)) for v in ('1', '"1"', "true", '"true"', "null", '""', "[]", "{}")}) == 8

ORDERS = '[{"id": 1, "state": "new", "total": 5}, {"id": 2, "state": "new", "total": 5}]'
def test_ids():
    assert ids_of(of(ORDERS)) == ["id"]
    # best first and at most three: id, uuid, key, slug, sku, code, number, names ending in "id", then name and title
    assert ids_of(of('[{"title": "a", "orderId": 1, "sku": "x", "name": "n"}, {"title": "b", "orderId": 2, "sku": "y", "name": "m"}]')) == ["sku", "orderId", "name"]
    assert ids_of(of('[{"id": 1}, {"id": 1}]')) == ids_of(of('[{"id": 1}, 2]')) == ids_of([]) == []
    assert sure_id_of(of('[{"id": 1, "name": "a"}]')) == "id" and sure_id_of(of('[{"name": "a"}]')) is None
```

`test_find`: `orders › the one with id 4821 › state` after a new entry came to the top; `"is": "4821"` fits 4821 and "4821"; a name with a dot; the entry left the list: `there=False, certain=True, left_a_list=True`; the list is gone too: `certain=False`; two entries with that id: `certain=False`; `{"at": 3}` of three: `certain=True, left_a_list=True`; a missing name in a group that's there: `certain=True`; a parent that is `null`: `certain=False`; a group where a list was: `certain=False`.
`test_entries`: with `by="id"` the mark stays when the state changes; an entry without the id, or with one that another has, is marked by its digest; with `by=""` all are.
`test_not_json`: HTML, `{"a": 1`, two values in a row, `NaN`, nothing at all. `test_too_deep`: 101 levels, and 1,900,000 opening brackets, in under a second. `test_encodings`: a BOM, and `charset=iso-8859-1`.
`test_dots`: a key of 8 characters or more in a text, in a name and as a number is `••••••••`, for `Bearer abcdefgh` also `abcdefgh` alone; a shorter one stays. (The caller leaves out Accept, Accept-Language, Content-Type and User-Agent: `ApiRequest.secrets` does that, with a test in `test_request.py`.) `hidden` also finds it with JSON's own escapes.
`test_trouble`: a filled `error` or `errors` that the last one hadn't; not for `null`, `false`, `""`, `[]`, `{}`; not if the last one had it, or if exactly it is chosen; `{"error": "x"}` after `{"status", "total"}` is `api_error`; `{"message": "x"}` after that is `another_shape`, and so is a list; one name in common is fine; without a last one, nothing is.
`test_for_screen`: names in their order, with `"10"` before `"2"` and `"__proto__"`.

- [ ] **Step 2: Run them.** `scripts/test.sh backend`. Expected: FAILED, no such modules.
- [ ] **Step 3: Implement.** `json.loads` with `parse_int=Num, parse_float=Num` and a `parse_constant` that raises; `RecursionError` is too deep. After that, one walk that isn't recursive cleans texts (`reading.normal` keeps what pages do about characters nobody sees), puts the dots and counts levels. An exponent is written out up to 30 digits.
- [ ] **Step 4: Run them.** Expected: passed.
- [ ] **Step 5: Commit** "Read an API's answer".

---

### Task 4: Rules for values

**Files:**
- Modify: `backend/app/pages/reading.py` (`Reading`), `backend/app/checks/{rules,decide}.py`, `backend/app/watches/schemas.py` (`wanted` of the new rule)
- Test: `backend/tests/checks/{test_rules,test_decide}.py`

**Interfaces:**
- Consumes: `Entry`.
- Produces: `Reading` gets `entries: tuple[Entry, ...] | None = None` and `missing_as: str = "area_missing"`. `RuleCode` gets `"becomes"`, whose `wanted` is `"true"` or `"false"` (otherwise 422 `word_missing`). `MISSING = ("area_missing", "value_missing", "entry_missing")` in `decide.py`, all three in `TROUBLES`, and `Decision.missing` counts each.

- [ ] **Step 1: Write the tests**

- `becomes`: false to true alerts with "In stock is true now"; true to true, and the first reading, don't; true, empty, true alerts, because it wasn't true at the last check; the other way round for `false`.
- `added` with `entries`: an entry whose text changes but not its mark is quiet; a new mark tells with its text; one that was away and comes back is quiet; an empty list at first and then two entries: "2 new in orders: …".
- `word` with `entries`: a new entry with the word alerts; a known one that gets the word alerts; one that had it stays quiet; one that loses it and gets it again alerts; a new one without it is quiet.
- `decide`: a missing value with `missing_as="entry_missing"` has that trouble; with `may_disappear` it's empty and a change; with `may_disappear` and `unsure=True` it stays a problem; `gone` with `seen=False, unsure=False` alerts, with `unsure=True` it's a problem.

- [ ] **Step 2: Run them.** `scripts/test.sh backend`. Expected: FAILED, on these only.
- [ ] **Step 3: Implement.** For `word`, the mark that is remembered gets a `+` while the entry has the word, and a remembered mark goes when the same entry is there with the other one. In `_is_problem`, `reading.unsure` comes first for every rule; pages only set it for `gone`, so nothing changes for them.
- [ ] **Step 4: Run them.** Run `scripts/test.sh backend checks`. Expected: both passed.
- [ ] **Step 5: Commit** "Rules for the values of an API".

---

### Task 5: Saving such a watch

**Files:**
- Create: `backend/migrations/versions/20261229_api_watches.py` (with `make migration name="api watches"`, then read and tidied)
- Modify: `backend/app/watches/{models,schemas,service,routes,many}.py`, `backend/app/jobs/queue.py`, `backend/app/alerts/telegram.py`
- Test: `backend/tests/watches/test_api_watches.py`, `backend/tests/test_queue.py`, `backend/tests/alerts/test_telegram.py`

**Interfaces:**
- Consumes: `RequestIn`, `Saved`, `to_save`, `same_site`, `Path`.
- Produces:
  - `Watch`: `kind: str = "page"` (or `"api"`), `request: dict | None`, `request_values: bytes | None`, `shape: dict | None`; property `can_be_opened -> bool` (a page, or a GET without headers and parameters)
  - `Area`: `path: list | None`, `new_by: str | None` (the id by which entries are new; `""`: anything in them; None: not settled yet)
  - `WatchIn`: `kind: Literal["page", "api"] = "page"`, `request: RequestIn | None`. `AreaIn`: `path: Path | None`, `new_by: str | None`. `WatchOut`: `kind`, `request` (names only), `can_be_opened`; `AreaOut`: `path`, `new_by`
  - `queue.FETCHES = ("fetch", "look")`; `service.CHECKS = ("check", "fetch")`, and `kind_of_check(watch) -> str`
  - `service.create(db, new, now, copy_of: Watch | None = None)`

- [ ] **Step 1: Write the tests** in `test_api_watches.py`

- Create, read and list: the values are nowhere in the answers or in plain in the table; without a name it's called after the host; its job is of the kind `fetch` and runs at once.
- Pause, resume, check now, delete, many at once and the state "being checked" work with that job.
- **An edit of `every_minutes`, or of a rule, without `request`, or with `value: null` for each name:** the values stay, and only a value with another rule starts over.
- An edit of the address within the site, method, body, a name or a value: everything starts over, `shape` is None.
- Another site with `value: null` is 422 `secret_missing`, "Enter the values of the headers again. They belonged to another site." With new values, and from `http` to `https`, it works.
- Duplicate copies the values.
- 422: `kind` in an edit that differs (`kind_fixed`); `https://name:secret@a.example/` (`password_in_address`, "Put the password into a header, where it's hidden."); an area without a path; a path that isn't one; the rules `picture`, `appears`, `replaced`, `looks`; `becomes` for a page; more than 20 values.
- Login, steps, box and selector of an API watch aren't saved.
- A page with JSON as today still works, and `test_watches.py` is untouched, except for the new fields in `test_create_and_read`.
- `test_queue.py`: `look` and `fetch` are taken while two pages are being checked, the urgent one first.
- `test_telegram.py`: "Open page" is "Open address" for an API that can be opened. If it can't, there's no such button and no address in the text.

- [ ] **Step 2: Run them.** `scripts/test.sh backend`. Expected: FAILED.
- [ ] **Step 3: Implement.** `STARTS_OVER` gets `path` and `new_by`, but a `new_by` of None leaves what was settled. The clean-up of `request_values` is that of the row.
- [ ] **Step 4: Run them.** Run `scripts/test.sh backend backup`. Expected: both passed.
- [ ] **Step 5: Commit** "Save a watch of an API".

---

### Task 6: Fetching while choosing

**Files:**
- Create: `backend/app/fetching/{models,looks,routes}.py`
- Modify: `backend/app/{main,models,checker}.py`, `backend/app/checks/clean_up.py`, `backend/app/pages/{preview,models,routes}.py`, the migration
- Test: `backend/tests/fetching/test_looks.py`, `backend/tests/checks/{test_clean_up,test_checker}.py`, `backend/tests/pages/test_preview.py`

**Interfaces:**
- Consumes: Tasks 2, 3 and 5.
- Produces:
  - `POST /api/fetches {"url", "request": RequestIn, "watch_id": UUID | null} -> 202 {"id"}`; `watch_id` is where `value: null` comes from, with the rule about the same site
  - `GET /api/fetches/{id} -> {"id", "state": "working" | "ready" | "failed", "problem": ProblemOut | null, "excerpt": str, "is_page": bool, "refused": bool, "answer": Json | null}`
  - table `api_look`; job kind `look`; `class Looks(sessions, fetcher, clock)` with `run(job)`
  - the news kind `"preview"` with the id of the look, as for pages
  - `Preview.is_data: bool`, also in `PreviewOut`: the browser shows JSON (`document.contentType` ends in `json`)

- [ ] **Step 1: Write the tests** with a fetcher that is a function: ready with the answer for the screen; each failure with its problem and its excerpt, with dots; HTML has `is_page`; a value of the saved watch is used, and one of another site refused; after a day the row is gone; a third try gives `fetcher_down`; the lane for `FETCHES` is `(4, 0)`. In `test_preview.py`: a JSON address is `is_data`, a page isn't.
- [ ] **Step 2: Run them.** `scripts/test.sh backend pages`. Expected: FAILED on these.
- [ ] **Step 3: Implement.** Parsing runs in a thread (`asyncio.to_thread`).
- [ ] **Step 4: Run them.** Expected: both passed.
- [ ] **Step 5: Commit** "Fetch an answer to choose from".

---

### Task 7: Checks

**Files:**
- Create: `backend/app/checks/saving.py`, `backend/app/fetching/checks.py`
- Modify: `backend/app/checks/run.py`, `backend/app/checker.py`
- Test: `backend/tests/fetching/test_checks.py`

**Interfaces:**
- Consumes: everything above.
- Produces: `saving.py` with `WatchBefore`, `Result`, `Outcome`, `Doubt` (today's `_Watch`, `_Result`, `_Outcome`, `Doubt`) and `class Saving(sessions, clock, channels)` with `async save(job, before, outcome)`; `WatchBefore` gets `settled: dict[UUID, str]` (new `new_by`) and `Outcome` gets `shape: dict | None`. `class ApiChecks(sessions, fetcher, clock, channels, wait: float = 4)` with `run(job)`.

- [ ] **Step 1: Move saving out of `run.py`,** without any other change. Run `scripts/test.sh backend checks`. Expected: both passed, with no test changed except for imports. Commit "Move saving a check to a file of its own".

- [ ] **Step 2: Write the tests** in `test_checks.py`, with the database and a fetcher that gives answers one after another. Its helper is `Watching`, as in `tests/pages/test_checks.py`.

- The first check saves texts, digests and the shape, without a change.
- A new order at the top: "orders 4821, state" has no change, and `added` tells about one entry. The state of an order changes: `added` is quiet.
- 1249.50 to 1249.5, 1000 to 1e3, and other order of names: no change. For `below 1300` and `1.299` as a number: 1.299, not 1299.
- Something empty, gone or missing is fetched again after `wait`, with POST too; if it's back, nothing has happened. Something that only changed is not.
- `gone`: the entry left the list, `null`, a missing name: "is gone". The list is missing too: the problem `value_missing`.
- Changes with `may_disappear` off: `entry_missing` with the name. On: empty, and a change.
- **Never a change,** for each of `changes` on "Everything", `may_disappear`, `gone` and `added`: status 500, HTML, half an answer, `{"error": "x"}` with status 200, a list instead of a group, a group with none of the names. The last good text, digest and shape stay.
- An empty list at the start with `new_by=None`: when two entries come, both are told and `new_by` is `id`; after that a change of one is quiet. A single entry with only a `name`: `""`.
- Problems alert after three checks, and the next good one clears them. `fetcher_down` is tried again in 5 minutes.
- Edited, paused or deleted meanwhile: nothing is saved. Three tries that never ended: `fetcher_down`.
- The watch is `shortened` with more than 200,000 characters.
- With a model: AI is asked with the text of the change, and neither the key nor the address is in the question.

- [ ] **Step 3: Run them.** Expected: FAILED, no `ApiChecks`.
- [ ] **Step 4: Implement `ApiChecks`.** Load; fetch; `parse`; `trouble_with`; a `Reading` per value (`entries` for `added` and `word`; `seen` is false for `null` and for what isn't there; `unsure` is `not certain`; the old text if the digest is the one in `known["digest"]`; `point="."` for a `Num`); `decide`; once more after `wait` if `look_again`; put the digests into `decision.known`; `Saving.save`.
- [ ] **Step 5: Run them.** Run `scripts/test.sh backend checks pages`. Expected: all passed.
- [ ] **Step 6: Commit** "Check a watch of an API".

---

### Task 8: The answer on the screen

**Files:**
- Create: `frontend/src/lib/{answer,request}.ts`, `frontend/src/lib/{answer,request}.test.ts`
- Modify: `frontend/src/lib/{types,rules}.ts`, `frontend/src/lib/rules.test.ts`

**Interfaces:**
- Produces, `types.ts`: `Answer = string | boolean | null | { n: string } | { t: string; number: … } | { l: Answer[]; ids: string[] } | { g: [string, Answer][] }`; `PathPart = { name: string } | { at: number } | { by: string; is: string }`; `Fetched` as `GET /api/fetches/{id}`; the new fields of `Watch`, `Area` and `Preview`; `RuleCode` with `"becomes"`.
- Produces, `answer.ts`:
  - `rows(answer: Answer, opened: ReadonlySet<string>, shown: ReadonlyMap<string, number>): Row[]`; `Row = { key: string; place: (string | number)[]; label: string; level: number; value: Answer; canOpen: boolean; isOpen: boolean } | { key: string; more: number; level: number }`. A list shows 50 entries, and 50 more each time
  - `openAtFirst(answer): Set<string>`, `search(answer, text): { places: (string | number)[][]; isCut: boolean }` (at most 200)
  - `at(answer, place): Answer`, `pathTo(answer, place): PathPart[]` (with the best id for each list), `waysTo(answer, place): { list: string; ways: PathPart[] }[]` (each id of the list, at most three, then `{ at }`), `sentenceFor(part): string` ("The one with id 4821, wherever it is", "Always the first one", "Always number 4"), `placeOf(answer, path): place | null`
  - `nameFor(answer, place, path): string` ("orders 4821, state", at most 100 characters), `shortly(value): string` ("list of 24", "4 values", the text)
  - `kindOf(value): ValueKind` (`text`, `number`, `text_with_number`, `yes_no`, `list`, `group`, `empty`), `rulesFor(kind): Rule[]` in the order of the spec's table, where `yes_no` has `becomes` twice
- Produces, `request.ts`: `secretParams(url): { url: string; found: { name: string; value: string }[] }`, `sameSite(a, b): boolean`, `isOpen(url): boolean` (http).

- [ ] **Step 1: Write the tests** for each of these, with one answer that has two levels of lists, the names `"10"`, `"2"` and `"__proto__"`, and `9007199254740993`. A list of 5,000 entries with 10 values each: `rows` and `search` in under 100 ms. `secretParams("api.example.com/x?api_key=abc&page=2")` gives `api.example.com/x?page=2` and `api_key`.
- [ ] **Step 2: Run them.** `scripts/test.sh frontend`. Expected: FAILED.
- [ ] **Step 3: Implement.** Pure functions, no React. Keys are `JSON.stringify(place)`.
- [ ] **Step 4: Run them.** Expected: passed.
- [ ] **Step 5: Commit** "Turn an answer into rows".

---

### Task 9: The switch and the request

**Files:**
- Create: `frontend/src/components/{more-options,wish-field}.tsx`, `frontend/src/components/fetching/{new-watch,api-form,request-options,use-fetch}.tsx`, `request-options.test.tsx` there
- Modify: `frontend/src/components/watch-form.tsx`, `frontend/src/components/chooser/use-preview.ts`, `frontend/src/app/(app)/watches/new/page.tsx`
- Test: `e2e/tests/api.spec.ts`, `e2e/playwright.config.ts` (group `api`), `scripts/test.sh` (`run_e2e_api`, with `logs_have_no_secrets e2e_api`)

**Interfaces:**
- Consumes: `POST /api/fetches`, `request.ts`.
- Produces: `<MoreOptions watch models ai onAi name onName hint>{children}</MoreOptions>` and `optionsFrom(values, form)`, which gives what both forms send; `<NewWatch logins models />`; `<ApiForm url onUrl models watch? pickAgain? onSwitch />`; `useFetch(): { fetched?: Fetched; loading: boolean; error?: string; excerpt?: string; isPage: boolean; load(url, request, watchId?) }`; `<RequestOptions value onChange saved isOpen />` with `type Request = { method; body; headers: Pair[]; params: Pair[] }`.

- [ ] **Step 1: Take the shared parts out of `watch-form.tsx`,** without a change on the screen. Run `scripts/test.sh frontend e2e_watching e2e_screens`. Expected: passed. Commit "Share parts of the watch form".

- [ ] **Step 2: Write the tests**

`request-options.test.tsx`: adding and removing a header; a saved value shows "Saved" with "Replace Authorization" and "Remove Authorization", and is sent as `value: null`; Text to send only with POST, with its hint; values are password fields without suggestions of the browser, and can be shown while they're typed.
`api.spec.ts`: the switch keeps the address, by keyboard as well; "Fetch" sends the header, and a 401 opens the request options and shows the excerpt; an address with `?api_key=` offers "Move api_key to the hidden values"; the hint for `http://`; HTML offers "Switch to Web page", which loads it there; a page with JSON offers "Switch to API", which fetches it.

- [ ] **Step 3: Run them.** `scripts/test.sh frontend e2e_api`. Expected: FAILED.
- [ ] **Step 4: Implement.** The switch looks like the one in the chooser (radio buttons in a `fieldset`, legend "What to watch"). `NewWatch` keeps the address and which side is showing. `useFetch` waits like `usePreview`, whose `useAsking` it shares.
- [ ] **Step 5: Run them.** Expected: passed.
- [ ] **Step 6: Commit** "Ask an API from the new watch screen".

---

### Task 10: Choosing values

**Files:**
- Create: `frontend/src/components/fetching/{value-chooser,value-tree,value-item}.tsx`, `value-tree.test.tsx` there
- Modify: `frontend/src/components/fetching/api-form.tsx`, `frontend/src/app/(app)/watches/[id]/edit/page.tsx`
- Test: `e2e/tests/api.spec.ts`, `e2e/tests/{every-screen.setup,every-screen.spec,after-acting.spec}.ts`, `e2e/sizes.ts`

**Interfaces:**
- Consumes: `answer.ts`, `useFetch`.
- Produces: `<ValueChooser answer chosen again? onToggle(place) onClose />`, a `dialog` that fills the window, with the search, the tree and Done; `<ValueTree>` with `role="tree"`; `<ValueItem answer area onChange onRemove />`.

- [ ] **Step 1: Write the tests**

`value-tree.test.tsx`: a row is read as "state, shipped, not ticked"; arrows go up, down, open and close; Space ticks; Home and End; "Show more" gives 50 more and keeps the focus; search shows what it finds with its path, "Nothing found" otherwise; "Everything" at the top; the 21st value can't be ticked and says why.
`api.spec.ts`, each to the alert or the change:
1. Fetch, tick `total` and the state of order 4821, Done, "falls below" and "changes", Start watching. A new order comes to the top: no change. The state changes: a change with before and after.
2. The entry by its place instead: "Always the first one".
3. A list with "something new is added", by id. The same with a list that is empty at first.
4. "Becomes true".
5. Editing: the key shows as "Saved", only the schedule changes, and the next check still has the key. Another site asks for it again.
6. A value that is gone: "Choose it again" on the watch opens choosing for this one, and it works again.
7. 5,000 entries at 390 px: choosing opens, and a search shows its result, within 2 seconds each.

- [ ] **Step 2: Run them.** `scripts/test.sh frontend e2e_api`. Expected: FAILED.
- [ ] **Step 3: Implement.** Levels move in by 1rem, from the fourth on no further, with the path in small letters above the row. A long value is cut to one line, and in full when its row is open. The ticked rows are those whose place a chosen path leads to (`placeOf`). In `ValueItem`: the name, "Now: …", which entry, for lists when an entry is new, the rule, and "May disappear" (not for "disappears or comes back").
- [ ] **Step 4: Every screen.** `every-screen.setup.ts` adds an API watch with a header, a long name and Arabic values, and one with a problem; the watch's page and its edit screen join the list, and `after-acting.spec.ts` opens the request options and choosing.
- [ ] **Step 5: Run them.** `scripts/test.sh frontend e2e_api e2e_screens`. Expected: all passed. Look at pictures of the form, choosing and a chosen value at 280, 390 and 1280 px, in light and dark.
- [ ] **Step 6: Commit** "Choose values in an API's answer".

---

### Task 11: The rest of the app

**Files:**
- Modify: `frontend/src/app/(app)/watches/[id]/page.tsx`, `frontend/src/lib/rules.ts` (`sentence`), `docs/PRD.md`, `docs/checklist.md`, `README.md`
- Test: `e2e/tests/{api,api-no-browser}.spec.ts`, `e2e/playwright.config.ts`, `scripts/test.sh`

- [ ] **Step 1: Write the tests.** The watch's page says "Fetched directly, without the browser." and for POST "Asks with POST."; "Tells you when it becomes true"; "Open address" only if it can be opened; no steps, login or picture; `value_missing`, `entry_missing` and `another_shape` have "Choose it again". Cards, search, pause, duplicate and "Check now" of an API watch. A change without pictures. `api-no-browser.spec.ts`: after `stop browser`, a change of an API watch is found and alerted, and choosing works.
- [ ] **Step 2: Run them.** `scripts/test.sh e2e_api`. Expected: FAILED.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Write it down.** PRD: JSON/API leaves "Later" ("PDF monitoring" stays), a section "Watching an API" that links to the design, the container `fetcher` in the picture and the table, sections 4.4 and 6. README: what it is, an example with a pretend key, the keys of APIs in the list of what has to be entered again after a restore without `ENCRYPTION_KEY`, and that Coolify's normal mode needs nothing extra for this. Checklist: a real API with a key, and one behind Cloudflare.
- [ ] **Step 5: Run them.** `scripts/test.sh e2e_api` and `make lint`. Expected: passed, exit 0.
- [ ] **Step 6: Commit** "Show API watches everywhere, and describe them".

## At the end

- [ ] `make lint` and `scripts/test.sh` with all 22 groups. Expected: all passed. Slow groups run side by side, and at most two e2e groups at a time.
- [ ] An installation of the version on `main` with a few watches is brought up to date with this one: the watches, their history and their schedule are the same.
- [ ] `git grep -nE "Bearer [A-Za-z0-9]{12,}|api_key=[A-Za-z0-9]{12,}"` finds only pretend keys.
