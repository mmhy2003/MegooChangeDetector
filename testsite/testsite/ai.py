"""Pretend AI models, of each kind that the app can ask."""

import asyncio
import json
from dataclasses import dataclass, field
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

OLLAMA_HAS = ["qwen3.5:4b", "gemma4:e4b"]


class Step(BaseModel):
    """What happens at one request."""

    answer: dict[str, Any] = {}
    text: str | None = None  # instead of the answer
    status: int = 200
    delay: float = 0


class AiControl(BaseModel):
    key: str  # of the requests this is for. With Ollama, which has no keys, the name of the model
    steps: list[Step] = []  # one after another, and the last one again and again
    refuses_structure: bool = False
    show_hangs: bool = False  # Ollama's /api/show


@dataclass
class Pretender:
    steps: list[Step] = field(default_factory=list)
    refuses_structure: bool = False
    show_hangs: bool = False
    asked: list[dict] = field(default_factory=list)


def add_ai(app: FastAPI) -> None:
    async def next_answer(key: str, body: dict, structured: bool) -> str | JSONResponse:
        model = app.state.store.ai.setdefault(key, Pretender())
        model.asked.append(body)
        if structured and model.refuses_structure:
            return _error(400, key, "response_format is not supported by this model")
        step = model.steps[0] if model.steps else Step()
        if len(model.steps) > 1:
            model.steps.pop(0)
        await asyncio.sleep(step.delay)
        if step.status != 200:
            return _error(step.status, key, f"You said: {json.dumps(body)}")  # some repeat everything
        return json.dumps(step.answer) if step.text is None else step.text

    @app.post("/ai/v1/chat/completions")
    async def openai(request: Request):
        body = await request.json()
        key = request.headers.get("authorization", "").removeprefix("Bearer ")
        answer = await next_answer(key, body, "response_format" in body)
        if not isinstance(answer, str):
            return answer
        choice = {"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": answer}}
        usage = {"prompt_tokens": 70, "completion_tokens": 30, "total_tokens": 100}
        about = {"id": "1", "object": "chat.completion", "created": 1, "model": body["model"]}
        return {**about, "choices": [choice], "usage": usage}

    @app.post("/ai/v1/messages")
    async def anthropic(request: Request):
        body = await request.json()
        tools = body.get("tools")
        structured = bool(tools) or "output_format" in body or "output_config" in body
        answer = await next_answer(request.headers.get("x-api-key", ""), body, structured)
        if not isinstance(answer, str):
            return answer
        content = {"type": "text", "text": answer}
        if tools:
            content = {"type": "tool_use", "id": "t", "name": tools[0]["name"], "input": json.loads(answer)}
        about = {"id": "1", "type": "message", "role": "assistant", "model": body["model"]}
        usage = {"input_tokens": 70, "output_tokens": 30}
        return {**about, "content": [content], "stop_reason": "tool_use" if tools else "end_turn", "usage": usage}

    @app.post("/ai/models/{model}:generateContent")
    async def gemini(model: str, request: Request):
        body = await request.json()
        key = request.headers.get("x-goog-api-key") or request.query_params.get("key", "")
        structured = "response_mime_type" in body.get("generationConfig", {})
        answer = await next_answer(key, body, structured)
        if not isinstance(answer, str):
            return answer
        content = {"role": "model", "parts": [{"text": answer}]}
        usage = {"promptTokenCount": 70, "candidatesTokenCount": 30, "totalTokenCount": 100}
        return {"candidates": [{"content": content, "finishReason": "STOP"}], "usageMetadata": usage}

    @app.post("/ollama/api/chat")
    async def ollama(request: Request):
        body = await request.json()
        if body["model"] not in app.state.store.ai:
            return JSONResponse({"error": f"model '{body['model']}' not found"}, 404)
        answer = await next_answer(body["model"], body, "format" in body)
        if not isinstance(answer, str):
            return answer
        about = {"model": body["model"], "created_at": "2026-01-01T00:00:00Z", "done": True, "done_reason": "stop"}
        message = {"role": "assistant", "content": answer}
        return {**about, "message": message, "prompt_eval_count": 70, "eval_count": 30}

    @app.post("/ollama/api/show")
    async def ollama_show(request: Request):
        name = (await request.json()).get("name")
        if name in app.state.store.ai and app.state.store.ai[name].show_hangs:
            await asyncio.sleep(3600)
        return {"model_info": {}, "template": "", "capabilities": ["completion"]}

    @app.get("/ollama/api/tags")
    def ollama_tags():
        return {"models": [{"name": name} for name in OLLAMA_HAS]}

    @app.post("/control/ai", status_code=204)
    def control(control: AiControl):
        model = app.state.store.ai.setdefault(control.key, Pretender())
        model.steps = control.steps
        model.refuses_structure, model.show_hangs = control.refuses_structure, control.show_hangs

    @app.get("/control/ai/{key:path}")
    def asked(key: str) -> list[dict]:
        found = app.state.store.ai.get(key)
        return found.asked if found else []


def _error(status: int, key: str, message: str) -> JSONResponse:
    # Real ones do this: "Incorrect API key provided: sk-…"
    text = f"Something is wrong with {key}. {message}"
    return JSONResponse({"error": {"message": text, "type": "error", "code": status}}, status)
