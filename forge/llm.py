"""LLM client wrapper for calling OpenAI-compatible Chat Completions API.

Why this module exists: it is the ONLY place that talks to the model provider.
The rest of Forge works with the small dataclasses below, so switching provider
(OpenAI, Groq, Gemini, Ollama) means changing `.env`, not code.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any

import openai
from dotenv import find_dotenv, load_dotenv

MAX_RETRIES = 8  # the SDK waits as long as a 429's retry-after asks; free tiers hit per-minute token limits


@dataclass
class ToolCall:
    """One tool request from the model."""

    id: str  # the model's id for this call; we must echo it back
    name: str
    arguments: str  # raw JSON string from the model, NOT parsed yet


@dataclass
class LLMReply:
    """Everything Forge needs from one model response, provider-independent."""

    text: str | None  # what the model said, if anything
    tool_calls: list[ToolCall] = field(default_factory=list)  # may be empty
    tokens_in: int = 0
    tokens_out: int = 0


@dataclass
class Settings:
    """Connection settings read from the environment / `.env`."""

    base_url: str
    api_key: str
    model: str


def load_settings() -> Settings:
    """Read FORGE_BASE_URL, FORGE_API_KEY, FORGE_MODEL so config lives in `.env`, not code.

    Raises RuntimeError naming the missing variable(s) if any is unset or empty.
    Must never include the API key's value in the error text.
    """
    load_dotenv(find_dotenv(usecwd=True))  # .env from where `forge` runs; never overrides set variables
    names = ("FORGE_BASE_URL", "FORGE_API_KEY", "FORGE_MODEL")
    values = {name: os.environ.get(name, "").strip() for name in names}
    missing = [name for name in names if not values[name]]
    if missing:
        # Only the variable NAMES go into the message, never their values.
        raise RuntimeError(
            f"Missing setting(s): {', '.join(missing)}. Copy .env.example to .env and fill them in."
        )
    return Settings(
        base_url=values["FORGE_BASE_URL"],
        api_key=values["FORGE_API_KEY"],
        model=values["FORGE_MODEL"],
    )


def _to_reply(response: Any) -> LLMReply:
    """Convert the SDK response object into our provider-independent LLMReply."""
    message = response.choices[0].message
    tool_calls = [
        ToolCall(id=call.id, name=call.function.name, arguments=call.function.arguments)
        for call in (message.tool_calls or [])
    ]
    usage = response.usage
    return LLMReply(
        text=message.content,
        tool_calls=tool_calls,
        tokens_in=usage.prompt_tokens if usage else 0,
        tokens_out=usage.completion_tokens if usage else 0,
    )


def chat(
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]],
    *,
    client: Any | None = None,
    model: str | None = None,
) -> LLMReply:
    """Send one Chat Completions request and convert the answer to an LLMReply.

    Why: the loop and planner should not know SDK details. `client` and `model`
    exist so tests can pass a fake client; by default both come from `load_settings()`.

    Rules:
    - Only send `tools=` when the list is non-empty (some providers reject `tools=[]`).
    - Retry exactly once on a network error (`openai.APIConnectionError`); if the
      second attempt also fails, let the error propagate.
    - If the response has no `usage`, report 0 tokens instead of crashing.
    """
    if client is None or model is None:
        settings = load_settings()
        if client is None:
            client = openai.OpenAI(base_url=settings.base_url, api_key=settings.api_key, max_retries=MAX_RETRIES)
        if model is None:
            model = settings.model

    request: dict[str, Any] = {"model": model, "messages": messages}
    if tools:
        request["tools"] = tools

    try:
        response = client.chat.completions.create(**request)
    except openai.APIConnectionError:
        # One retry for a flaky network; a second failure propagates to the caller.
        response = client.chat.completions.create(**request)
    return _to_reply(response)
