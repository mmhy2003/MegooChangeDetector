"""Why a model doesn't answer, in words for the user."""

import re
from urllib.parse import urlsplit

from app.ai.models import AiModel

PROVIDERS = {
    "openai": "OpenAI",
    "anthropic": "Anthropic",
    "gemini": "Google",
    "mistral": "Mistral",
    "openrouter": "OpenRouter",
    "ollama": "Ollama",
}

SENTENCES = {
    "refused_key": "{provider} doesn't accept the key. Enter it again.",
    "no_credit": "The account at {provider} has no credit left.",
    "too_many": "{provider} asks to wait: too many requests.",
    "unknown_model": "{provider} doesn't know the model “{model}”.",
    "unreachable": "{provider} can't be reached.",
    "too_slow": "{name} takes too long to answer. A smaller model may help.",
    "helper_down": "The part of the app that asks AI isn't running. Look at “make logs” on the server.",
}
OF_OLLAMA = {
    "unknown_model": "Ollama doesn't have the model “{model}”.",
    "unreachable": "{address} can't be reached. Ollama must listen on the network: OLLAMA_HOST=0.0.0.0.",
}
UNUSABLE = "{name} doesn't give usable answers. Another model may work better."


def provider_name(provider: str, address: str | None) -> str:
    return PROVIDERS.get(provider) or urlsplit(address or "").netloc


def is_local(provider: str, model: str) -> bool:
    """Whether what it's asked stays with the user. Ollama also passes on to models of its own cloud."""
    return provider == "ollama" and not re.search(r"[-:]cloud$", model)


def explain(model: AiModel) -> str | None:
    if model.problem is None:
        return None
    ollama = OF_OLLAMA.get(model.problem) if model.provider == "ollama" else None
    sentence = (ollama or SENTENCES.get(model.problem, UNUSABLE)).format(
        provider=provider_name(model.provider, model.address),
        name=model.name,
        model=model.model,
        address=model.address,
    )
    return f"{sentence} It has: {model.problem_detail}." if model.problem_detail else sentence
