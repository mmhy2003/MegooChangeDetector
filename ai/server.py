"""Asks AI models, for the checker. It keeps nothing, and has nothing worth stealing.

LiteLLM runs in here and nowhere else, because its releases have been tampered with before. Its error
messages can contain the key and the text of a page, so they never leave this file.
"""

import asyncio
import json
import logging
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any, Literal, get_args

import aiohttp
import jsonschema
from aiohttp import web

AT_ONCE = 8  # the checker asks each model one or two questions at a time
STUCK_AFTER = float(os.environ.get("STUCK_AFTER", 60))  # seconds beyond a question's own limit
ROOM_TO_THINK = 3000  # tokens
OLLAMA_CONTEXT = 8192  # tokens. Its own default can be shorter, and it cuts without a word
LARGEST = 2_000_000  # bytes of a question

Provider = Literal["openai", "anthropic", "gemini", "mistral", "openrouter", "ollama", "other"]
NAMES = {"ollama": "ollama_chat", "other": "openai"}  # where LiteLLM calls it something else


@dataclass(frozen=True)
class Question:
    provider: Provider
    model: str
    key: str | None = field(repr=False)
    address: str | None
    system: str = field(repr=False)
    user: str = field(repr=False)
    schema: dict[str, Any]
    seconds: float
    longest_answer: int


class Failed(Exception):
    def __init__(self, code: str, after: int | None = None, tokens: tuple[int, int] = (0, 0)):
        super().__init__(code)
        self.code = code
        self.tokens = tokens  # in and out, which have to be paid all the same
        self.after = after  # seconds that the provider asks to wait


def load():
    """Takes ten seconds and 250 MB, so only when there's a first question."""
    for what in ("MODEL_COST_MAP", "ANTHROPIC_BETA_HEADERS", "AUTOROUTER_PRESETS", "BLOG_POSTS", "POLICY_TEMPLATES"):
        os.environ[f"LITELLM_LOCAL_{what}"] = "True"  # or it downloads them from GitHub
    import litellm

    litellm.suppress_debug_info = True
    litellm.telemetry = False
    litellm.drop_params = True  # leaves out what a model doesn't know, such as reasoning_effort
    litellm.turn_off_message_logging = True
    for name in ("LiteLLM", "LiteLLM Router", "LiteLLM Proxy"):
        logging.getLogger(name).setLevel(logging.CRITICAL + 1)
    return litellm


def ask(litellm, question: Question, until: float) -> dict[str, Any]:
    """Runs in a thread, because LiteLLM sometimes stops everything around it."""
    try:
        return _ask(litellm, question, until, structured=True)
    except litellm.BadRequestError as error:
        if (code := _code(litellm, error)) != "failed":
            raise Failed(code) from None
    # It may not know what a structure is. Then in words.
    return _ask(litellm, question, until, structured=False)


def _ask(litellm, question: Question, until: float, structured: bool) -> dict[str, Any]:
    left = until - time.monotonic()
    if left <= 0:
        raise Failed("too_slow")
    if question.provider == "gemini":
        _make_known(litellm, question.model)
    system = question.system
    more: dict[str, Any] = {"max_tokens": question.longest_answer}
    if question.provider == "ollama":
        more |= {"num_ctx": OLLAMA_CONTEXT, "keep_alive": "10m", "temperature": 0, "reasoning_effort": "none"}
    else:
        more["max_tokens"] += ROOM_TO_THINK
        if structured:
            more["reasoning_effort"] = "low"
    if structured:
        schema = {"name": "answer", "strict": True, "schema": question.schema}
        more["response_format"] = {"type": "json_schema", "json_schema": schema}
    else:
        system += f"\n\nAnswer only with JSON that fits this schema:\n{json.dumps(question.schema)}"
    try:
        response = litellm.completion(
            model=f"{NAMES.get(question.provider, question.provider)}/{question.model}",
            api_base=question.address,
            api_key=question.key or "none",
            messages=[{"role": "system", "content": system}, {"role": "user", "content": question.user}],
            timeout=left,
            num_retries=0,
            max_retries=0,
            **more,
        )
        text, usage = response.choices[0].message.content, response.usage
    except litellm.BadRequestError as error:
        if structured:
            raise
        raise Failed(_code(litellm, error)) from None
    except Exception as error:
        raise Failed(_code(litellm, error), _after(error)) from None
    tokens = usage.prompt_tokens, usage.completion_tokens
    try:
        answer = _read(text, question.schema)
    except ValueError:
        raise Failed("bad_answer", tokens=tokens) from None
    return {"answer": answer, "tokens_in": tokens[0], "tokens_out": tokens[1]}


def _make_known(litellm, model: str) -> None:
    """With a Gemini model that it doesn't know, LiteLLM mixes our instructions into the text of the page."""
    name = f"gemini/{model}"
    if name not in litellm.model_cost:
        can = {"supports_response_schema": True, "supports_system_messages": True}
        litellm.register_model({name: {"litellm_provider": "gemini", "mode": "chat", **can}})


def _code(litellm, error: Exception) -> str:
    status = getattr(error, "status_code", None)
    match error:
        case litellm.Timeout():
            return "too_slow"
        case litellm.ContextWindowExceededError():
            return "too_long"
        case litellm.ContentPolicyViolationError():
            return "refused_text"
        case _ if status in (401, 403):
            return "refused_key"
        case _ if status in (402, 404, 429):
            return {402: "no_credit", 404: "unknown_model", 429: "too_many"}[status]
        case _ if _is_about_the_connection(error):
            return "unreachable"
    return "failed"


def _is_about_the_connection(error: BaseException | None) -> bool:
    seen = set()
    while error is not None and id(error) not in seen:
        seen.add(id(error))
        if isinstance(error, OSError) or type(error).__name__ in ("ConnectError", "ClientConnectorError"):
            return True
        error = error.__cause__ or error.__context__
    return False


def _after(error: Exception) -> int | None:
    headers = getattr(getattr(error, "response", None), "headers", None) or {}
    value = headers.get("retry-after", "")
    return int(value) if value.isdecimal() else None


def _read(text: str | None, schema: dict[str, Any]) -> dict[str, Any]:
    """The JSON in the answer. Some models put it into a sentence. Raises ValueError if it doesn't fit."""
    text = text or ""
    found = re.search(r"\{.*\}", text, re.DOTALL)
    try:
        answer = json.loads(found[0] if found else text)
        jsonschema.validate(answer, schema)
    except (RecursionError, jsonschema.ValidationError):
        raise ValueError from None
    return answer


def _error(failed: Failed) -> dict[str, Any]:
    tokens = {"tokens_in": failed.tokens[0], "tokens_out": failed.tokens[1]}
    return {"error": failed.code, "after": failed.after, "has": [], **tokens}


async def models_of_ollama(address: str) -> list[str]:
    try:
        async with (
            aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=5)) as http,
            http.get(f"{address.rstrip('/')}/api/tags") as response,
        ):
            return [str(model["name"]) for model in (await response.json())["models"]][:20]
    except (aiohttp.ClientError, TimeoutError, OSError, ValueError, KeyError, TypeError):
        return []


class Server:
    def __init__(self):
        self.threads = ThreadPoolExecutor(AT_ONCE)
        self.loading: asyncio.Future | None = None
        self.overdue: dict[int, float] = {}  # when each running question should have ended

    def app(self) -> web.Application:
        app = web.Application(client_max_size=LARGEST)
        app.router.add_get("/health", self.health)
        app.router.add_post("/ask", self.answer)
        return app

    async def health(self, _: web.Request) -> web.Response:
        return web.Response(text="ok")

    async def answer(self, request: web.Request) -> web.Response:
        try:
            question = Question(**await request.json())
            if question.provider not in get_args(Provider):
                raise ValueError
        except (ValueError, TypeError):
            return web.json_response({"error": "not a question"}, status=400)
        try:
            return web.json_response(await self.ask(question))
        except Failed as failed:
            result = _error(failed)
        except Exception as error:
            print("A question failed:", type(error).__name__)  # not its message
            result = _error(Failed("failed"))
        if result["error"] == "unknown_model" and question.provider == "ollama" and question.address:
            result["has"] = await models_of_ollama(question.address)
        return web.json_response(result)

    async def ask(self, question: Question) -> dict[str, Any]:
        loop = asyncio.get_running_loop()
        if self.loading is None:
            self.loading = loop.run_in_executor(self.threads, load)
        try:
            litellm = await asyncio.shield(self.loading)
        except Exception:
            self.loading = None
            raise
        until = time.monotonic() + question.seconds

        def run() -> dict[str, Any]:
            self.overdue[id(question)] = until + STUCK_AFTER
            try:
                return ask(litellm, question, until)
            finally:
                del self.overdue[id(question)]

        try:
            async with asyncio.timeout(question.seconds + 1):
                return await loop.run_in_executor(self.threads, run)
        except TimeoutError:
            raise Failed("too_slow") from None

    async def watch(self) -> None:
        """A thread can't be stopped. When all of them are stuck, only starting over helps."""
        while True:
            await asyncio.sleep(1)
            late = [end for end in list(self.overdue.values()) if end < time.monotonic()]
            if len(late) >= AT_ONCE:
                print("All questions are stuck. Starting over")
                os._exit(1)


async def main() -> None:
    server = Server()
    runner = web.AppRunner(server.app(), access_log=None)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", int(os.environ.get("PORT", 8400))).start()  # noqa: S104
    await server.watch()


if __name__ == "__main__":
    asyncio.run(main())
