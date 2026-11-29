"""Tool call dispatcher: turns one ToolCall from the model into one ToolResult, never a crash.

Why this module exists: the model WILL make mistakes: a tool name that does not exist,
broken JSON, a number where text was expected, a path outside the workspace. If any of
those crashed Forge, one bad reply would end the whole run. Instead every problem becomes
short error text the model reads on its next turn, so it can correct itself.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass

from pydantic import ValidationError

import forge.tools  # noqa: F401  (importing runs the @tool decorators, filling REGISTRY)
from forge.llm import ToolCall
from forge.registry import REGISTRY
from forge.tools import Context, ToolError


@dataclass
class ToolResult:
    """What happened when we tried to run one tool call."""

    ok: bool  # False for ANY problem, so traces and evals can count tool errors
    output: str  # what the model will read: the tool's output, or the error text
    latency_ms: int  # how long dispatch took, for the trace (T5)


def dispatch(call: ToolCall, ctx: Context, allow: set[str] | None = None) -> ToolResult:
    """Check and run one tool call, turning every failure into text the model can act on.

    Order: 1) is the tool known and allowed?  2) is `arguments` valid JSON?
    3) do the arguments match the tool's Pydantic model?  4) run it; catch what it raises.
    `allow=None` means every registered tool may run (the MCP server passes a smaller set).
    """
    start = time.perf_counter()
    ok, output = _run(call, ctx, allow)
    latency_ms = int((time.perf_counter() - start) * 1000)
    return ToolResult(ok=ok, output=output, latency_ms=latency_ms)


def _run(call: ToolCall, ctx: Context, allow: set[str] | None) -> tuple[bool, str]:
    """The four checks, in order. Returns (ok, text for the model)."""
    # 1) Known and allowed?
    usable = [name for name in REGISTRY if allow is None or name in allow]
    if call.name not in usable:
        return False, f"Error: unknown tool '{call.name}'. Valid tools: {', '.join(usable)}."
    spec = REGISTRY[call.name]

    # 2) Valid JSON? Some models send "" for a tool with no arguments; treat that as {}.
    try:
        raw = json.loads(call.arguments) if call.arguments.strip() else {}
    except json.JSONDecodeError as err:
        return False, f"Error: arguments for '{call.name}' are not valid JSON ({err.msg}). Send a JSON object."

    # 3) Right shape and types?
    try:
        args = spec.args_model.model_validate(raw)
    except ValidationError as err:
        return False, f"Error: bad arguments for '{call.name}': {_short(err)}."

    # 4) Run it.
    try:
        return True, spec.fn(args, ctx)
    except ToolError as err:  # the model's mistake: the message already says how to fix it
        return False, f"Error: {err}"
    except Exception as err:  # a bug or an OS problem: report it, keep the run alive
        return False, f"Error: tool '{call.name}' crashed with {type(err).__name__}: {err}"


def _short(err: ValidationError) -> str:
    """Pydantic's full message is long and has URLs; keep one 'field: problem' per error."""
    parts = []
    for e in err.errors():
        field = ".".join(str(x) for x in e["loc"]) or "arguments"
        parts.append(f"{field}: {e['msg']}")
    return "; ".join(parts)
