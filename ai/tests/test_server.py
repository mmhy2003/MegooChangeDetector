import asyncio
import json
import re
import time
from pathlib import Path

import pytest
from conftest import ADDRESSES, GOOD, SITE

PROVIDERS = list(ADDRESSES)


@pytest.mark.parametrize("provider", PROVIDERS)
async def test_gets_a_fixed_answer(provider, ask, pretend, asked):
    key = await pretend(GOOD)
    assert await ask(provider, key) == {"answer": GOOD, "tokens_in": 70, "tokens_out": 30}
    (body,) = await asked(key)
    sent = json.dumps(body)
    assert "The rules" in sent and "TEXT-OF-THE-PAGE" in sent and '"enum": ["a", "b"]' in sent


async def test_rules_and_page_stay_apart(ask, pretend, asked):
    """Also with a Gemini model that is newer than LiteLLM."""
    key = await pretend(GOOD)
    await ask("gemini", key)
    (body,) = await asked(key)
    assert "The rules" in json.dumps(body["system_instruction"])
    assert body["contents"] == [{"role": "user", "parts": [{"text": "TEXT-OF-THE-PAGE"}]}]


async def test_ollama_is_asked_for_enough_room_and_no_thinking(ask, pretend, asked):
    key = await pretend(GOOD)
    await ask("ollama", key)
    (body,) = await asked(key)
    assert body["think"] is False and body["keep_alive"] == "10m"
    assert body["options"] == {"num_ctx": 8192, "num_predict": 500, "temperature": 0}


async def test_the_others_get_room_to_think(ask, pretend, asked):
    key = await pretend(GOOD)
    await ask("other", key)
    (body,) = await asked(key)
    assert (body.get("max_tokens") or body.get("max_completion_tokens")) == 3500


async def test_other_works_without_a_key(ask, http):
    async with http.post(f"{SITE}/control/ai", json={"key": "none", "steps": [{"answer": GOOD}]}):
        pass
    assert (await ask("other", None))["answer"] == GOOD


@pytest.mark.parametrize("provider", ["openai", "anthropic", "gemini", "ollama", "other"])
async def test_asks_without_the_structure_if_it_is_refused(provider, ask, pretend, asked):
    text = f"Sure! Here it is:\n```json\n{json.dumps(GOOD)}\n```"
    key = await pretend({"text": text}, refuses_structure=True)
    assert (await ask(provider, key))["answer"] == GOOD
    first, second = await asked(key)
    assert '"additionalProperties"' not in json.dumps(second)  # not as a structure…
    assert "additionalProperties" in json.dumps(second)  # …but in the instructions


@pytest.mark.parametrize("text", ["", "I can't say.", "{", '{"alert": true}', '{"alert": "yes", "why": "a"}', "[]"])
async def test_an_answer_that_does_not_fit(text, ask, pretend):
    key = await pretend({"text": text})
    answer = await ask("other", key)
    assert (answer["error"], answer["tokens_in"]) == ("bad_answer", 70)


@pytest.mark.parametrize("provider", ["openai", "anthropic", "gemini", "ollama", "other"])
@pytest.mark.parametrize(
    "status, code",
    [(401, "refused_key"), (402, "no_credit"), (403, "refused_key"), (404, "unknown_model"), (429, "too_many"), (500, "failed")],
)
async def test_says_what_went_wrong_and_nothing_else(provider, status, code, ask, pretend, server):
    key = await pretend({"status": status})
    answer = await ask(provider, key)
    assert answer["error"] == code
    for text in (json.dumps(answer), server.output):
        assert "SECRET" not in text and "TEXT-OF-THE-PAGE" not in text and "The rules" not in text


async def test_an_unknown_ollama_model_lists_the_known_ones(ask):
    answer = await ask("ollama", "not-there")
    assert (answer["error"], answer["has"]) == ("unknown_model", ["qwen3.5:4b", "gemma4:e4b"])


@pytest.mark.parametrize("provider", ["ollama", "other"])
async def test_nobody_answers(provider, ask):
    for address in ("http://testsite:9", "http://nobody.invalid"):
        assert (await ask(provider, "k", address=address))["error"] == "unreachable"


async def test_a_slow_model_is_given_up(ask, pretend):
    await ask("other", await pretend(GOOD))  # so that LiteLLM is loaded
    for provider in ("ollama", "other", "anthropic"):
        key, start = await pretend({"answer": GOOD, "delay": 30}), time.monotonic()
        assert (await ask(provider, key, seconds=2))["error"] == "too_slow"
        assert time.monotonic() - start < 4


async def test_a_hanging_ollama_does_not_stop_other_questions(ask, pretend):
    good = await pretend(GOOD)
    await ask("other", good)
    slow = asyncio.create_task(ask("ollama", await pretend(GOOD, show_hangs=True), seconds=3))
    await asyncio.sleep(0.5)
    start = time.monotonic()
    assert (await ask("other", good))["answer"] == GOOD
    assert time.monotonic() - start < 2
    assert "answer" in (answer := await slow) or answer["error"] == "too_slow"


async def test_starts_over_when_all_threads_are_stuck(ask, pretend, server_to_break):
    await ask("other", await pretend(GOOD), at=server_to_break)
    key = await pretend(GOOD, show_hangs=True)
    await asyncio.gather(*(ask("ollama", key, at=server_to_break, seconds=1) for _ in range(8)))
    assert await asyncio.to_thread(server_to_break.process.wait, 15) == 1  # and Docker starts it again


async def test_nonsense_is_refused(server, http):
    for body in (b"", b"[]", b'{"provider": "x"}'):
        async with http.post(f"{server.address}/ask", data=body) as response:
            assert response.status == 400


async def test_talks_to_nobody_else(ask, pretend, server):
    for provider in PROVIDERS:
        await ask(provider, await pretend(GOOD))
    ours = {"testsite", "nobody.invalid"}  # the second one from test_nobody_answers, on the same server
    assert server.looked_up <= ours | {"127.0.0.1", "0.0.0.0", "None"}  # noqa: S104
    assert server.output == ""


def test_no_package_is_younger_than_two_weeks():
    lock = Path("uv.lock").read_text()
    assert 'exclude-newer-span = "P14D"' in lock
    assert re.search(r'name = "litellm"\nversion = "([\d.]+)"', lock)[1] in Path("pyproject.toml").read_text()
