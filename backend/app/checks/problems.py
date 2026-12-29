"""Why a watch can't be checked, in words for the user."""

from datetime import datetime
from typing import NamedTuple, Self

from pydantic import BaseModel


class Problem(NamedTuple):
    title: str
    advice: str


# {detail} is the status, a technical reason or the name of an area. It can be missing.
PROBLEMS = {
    "no_answer": Problem(
        "The site doesn't answer",
        "Check the address. If it's right, the site may be down, and the next check tries again.",
    ),
    "too_slow": Problem(
        "The page takes too long to load",
        "The next check tries again. If it stays slow, check it less often or choose fewer areas.",
    ),
    "refused": Problem(
        "The site refuses to show the page ({detail})",
        "It may need a login, or it may not want automatic visits. Checking less often can help.",
    ),
    "not_there": Problem(
        "The page is gone",
        "The site says this address no longer exists. If the page has moved, edit the watch.",
    ),
    "site_error": Problem(
        "The site has a problem ({detail})",
        "This usually passes by itself. The next check tries again.",
    ),
    "cloudflare": Problem(
        "Cloudflare asks for a check",
        "The app can try to pass it with FlareSolverr. On the server, set COMPOSE_PROFILES=cloudflare in "
        ".env and run “make up”.",
    ),
    "cloudflare_blocked": Problem(
        "Blocked by Cloudflare",
        "The site didn't accept the app's visit. It's tried again, less and less often. Some sites never "
        "allow it.",
    ),
    "cloudflare_helper": Problem(
        "FlareSolverr isn't answering",
        "The site asks for Cloudflare's check, and the app needs FlareSolverr for that. It's tried again in "
        "5 minutes. If this stays, look at “make logs” on the server.",
    ),
    "not_a_page": Problem(
        "This isn't a web page",
        "The address leads to a file, and the app can only watch pages. Edit the watch to change it.",
    ),
    "browser_stopped": Problem(
        "The app's browser stopped",
        "It usually comes back by itself. If this stays, run “make up” on the server.",
    ),
    "signed_out": Problem(
        "Signed you out",
        "Sign in again, and then load the page once more.",
    ),
    "login_unclear": Problem(
        "Can't tell whether you're still signed in",
        "The site has changed. Sign in again, so that the app can learn what it looks like now.",
    ),
    "step_failed": Problem(
        "Can't tap “{detail}”",
        "The page has changed. Get it ready again.",
    ),
    "part_covered": Problem(
        "Something is in the way of “{detail}”",
        "Get the page ready again, and close it.",
    ),
    "part_moves": Problem(
        "“{detail}” keeps moving",
        "It can't be compared like that. Hide what moves, or watch something else.",
    ),
    "not_loaded": Problem(
        "The picture in “{detail}” didn't load",
        "The next check tries again. If this stays, look at the page.",
    ),
    "area_missing": Problem(
        "Can't find “{detail}”",
        "The page has changed. Pick the area again.",
    ),
    # Only for watches of an API
    "api_refused": Problem(
        "The API refuses the request ({detail})",
        "Check the key in the request options.",
    ),
    "api_too_often": Problem(
        "The API gets too many requests",
        "It limits how often it can be asked. Check less often.",
    ),
    "api_not_there": Problem(
        "There's nothing at this address",
        "Check the address. If the API has moved, edit the watch.",
    ),
    "api_not_accepted": Problem(
        "The API doesn't accept the request ({detail})",
        "Check the method, the headers and the text to send.",
    ),
    "api_too_slow": Problem(
        "The API takes too long to answer",
        "The next check tries again. If it stays slow, ask it for less.",
    ),
    "answer_too_large": Problem(
        "The answer is too large",
        "The app reads up to 2 MB. Many APIs can be asked for less, such as for fewer entries.",
    ),
    "not_json": Problem(
        "The answer isn't JSON",
        "The app can only read JSON. If this address is a web page, add it as one.",
    ),
    "api_error": Problem(
        "The API answers with an error",
        "This usually passes by itself. The next check tries again.",
    ),
    "another_shape": Problem(
        "The answer looks completely different",
        "Fetch it again, and choose the values again.",
    ),
    "value_missing": Problem(
        "Can't find “{detail}”",
        "The answer has changed. Choose the value again.",
    ),
    "entry_missing": Problem(
        "“{detail}” isn't in the list any more",
        "If that's normal, tick “May disappear” for it. Or choose another value.",
    ),
    "api_cloudflare": Problem(
        "Cloudflare asks for a check",
        "This API only answers browsers. If the site shows the same on a page, watch that page.",
    ),
    "own_address": Problem(
        "This address belongs to the app itself",
        "It can't be watched. Use another address.",
    ),
    "fetcher_down": Problem(
        "The app's helper for APIs isn't answering",
        "It's tried again in 5 minutes. If this stays, run “make up” on the server.",
    ),
    "key_unreadable": Problem(
        "The saved key can't be read",
        "ENCRYPTION_KEY has changed on the server. Edit the watch, and enter the key again.",
    ),
}
# Where the detail says what to do
ADVICE = {
    (
        "no_answer",
        "certificate",
    ): "Its certificate isn't valid. If it's your own server, give it one that is, or use its http address.",
}


def explain(code: str, detail: str | None = None) -> Problem:
    title, advice = PROBLEMS[code]
    advice = ADVICE.get((code, detail), advice)
    if not detail:
        title = title.replace(" ({detail})", "").replace("“{detail}”", "a part of the page")
    return Problem(title.replace("{detail}", detail or ""), advice)


class ProblemOut(BaseModel):
    """A problem as the API gives it."""

    code: str
    title: str
    advice: str
    since: datetime | None = None
    failures: int = 1

    @classmethod
    def of(cls, code: str, detail: str | None, since: datetime | None = None, failures: int = 1) -> Self:
        title, advice = explain(code, detail)
        return cls(code=code, title=title, advice=advice, since=since, failures=failures)
