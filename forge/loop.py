"""Harness loop: the agent itself. Ask the model, run the tools it picks, repeat, stop.

Why this module exists: the model can only reply with text. This loop is what turns those
replies into actions: it sends the conversation and the tool menu, runs each tool call
through the dispatcher, feeds the result back, and stops on `finish`, on a reply with no
tool calls, on an LLM error, or when the step limit is reached.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

import openai

from forge.checks import Snapshot, compare, snapshot_workspace
from forge.dispatch import dispatch
from forge.gates import after_tool
from forge.llm import LLMReply, chat
from forge.registry import openai_schemas
from forge.tools import Context
from forge.trace import Tracer

SYSTEM_PROMPT = """You are Forge, a careful coding agent. You work only inside the user's \
workspace folder, using the tools you are given. Paths are relative to the workspace.

How to work:
1. Look before you change: use list_dir, grep and read_file to find the relevant code.
2. Make small, exact changes with edit_file. Use write_file only for new files.
3. Run run_tests to check your change. If tests fail, read the output and fix the cause.
   After a successful edit you also get a line starting with "GATE:". That IS the full test
   result, so only call run_tests again if you need the failure details.
   A line starting with "CHECKS:" warns that your change deleted or weakened a test, added an
   import cycle or a package, or touched files unrelated to the task. Fix the cause, or explain
   in finish why the task needs it.
4. When the task is done, or cannot be done, call finish with a one or two sentence summary.
Do not ask the user questions; act with the tools."""

BASIC_TOOLS = {"read_file", "write_file", "edit_file", "list_dir", "grep", "run_tests", "finish"}
ChatFn = Callable[[list[dict[str, Any]], list[dict[str, Any]]], LLMReply]
EventFn = Callable[..., None]


@dataclass
class RunConfig:
    """The limits and switches for one run."""

    workspace: Path
    max_steps: int = 25
    gates: bool = True
    mode: Literal["react", "plan"] = "react"
    output_budget: int = 4000  # max characters of tool output sent to the model (used in T7)
    runs_dir: Path = Path("runs")  # where trace folders go; kept OUTSIDE the workspace
    repo_map: bool = True  # T16 tools on the menu + T17 change checks after edits


@dataclass
class RunResult:
    """How a run ended. The eval (T13) still re-runs the tests itself instead of trusting this."""

    status: Literal["finished", "max_steps", "error"]
    steps: int  # number of model calls made
    tokens_in: int
    tokens_out: int
    summary: str


def run(
    task: str,
    cfg: RunConfig,
    *,
    chat_fn: ChatFn = chat,
    tracer: Tracer | None = None,
    on_event: EventFn | None = None,
    baseline: Snapshot | None = None,
) -> RunResult:
    """Run the agent on one task until it finishes or hits a limit.

    `chat_fn` is the real LLM by default; tests pass a fake that plays back scripted replies.
    `on_event(event, **fields)` is called for every trace event so the CLI can print progress
    while this function itself never prints.
    `baseline` is the change-check snapshot; plan mode passes the one taken before step 1.
    """
    ctx = Context(workspace=cfg.workspace)
    checks = None
    if cfg.repo_map:
        start = baseline or snapshot_workspace(ctx.workspace)

        def checks() -> list[str]:
            return compare(start, snapshot_workspace(ctx.workspace), task)

    tracer = tracer or Tracer(new_run_dir(cfg.runs_dir))

    def emit(event: str, **fields: Any) -> None:
        tracer.log(event, **fields)
        if on_event is not None:
            on_event(event, **fields)

    tools = openai_schemas(None if cfg.repo_map else BASIC_TOOLS)
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": task},
    ]
    tokens_in = tokens_out = 0
    emit("run_start", task=task, workspace=str(ctx.workspace), max_steps=cfg.max_steps, gates=cfg.gates)

    for step in range(1, cfg.max_steps + 1):
        # 1) Ask the model. A failure here (network, bad key, provider error) ends the run cleanly.
        try:
            reply = chat_fn(messages, tools)
        except Exception as err:
            if _is_rejected_tool_call(err):
                # The provider refused the reply because the model named a tool that is not on
                # the menu (gpt-oss sometimes invents e.g. 'repo_browser.search'). That is the
                # model's mistake, so tell it the valid names and use up one step, not the run.
                emit("error", step=step, message=f"Provider rejected a tool call: {err}", recovered=True)
                valid = ", ".join(t["function"]["name"] for t in tools)
                messages.append(
                    {
                        "role": "user",
                        "content": f"Your last tool call was rejected: it named a tool that does not "
                        f"exist or its arguments were not valid JSON. Only these tools exist: {valid}. "
                        "Try again with one of them and a valid JSON object of arguments.",
                    }
                )
                continue
            summary = f"LLM call failed: {type(err).__name__}: {err}"
            emit("error", step=step, message=summary)
            return _end(emit, "error", step, tokens_in, tokens_out, summary)

        tokens_in += reply.tokens_in
        tokens_out += reply.tokens_out
        emit(
            "llm_call",
            step=step,
            tokens_in=reply.tokens_in,
            tokens_out=reply.tokens_out,
            text=reply.text,
            tool_calls=[c.name for c in reply.tool_calls],
        )
        # 2) Remember what the model said, including the tool calls it asked for.
        messages.append(_assistant_message(reply))

        # 3) No tool calls: the model is talking, not acting. Treat that as done.
        if not reply.tool_calls:
            summary = reply.text or "(the model stopped without a summary)"
            return _end(emit, "finished", step, tokens_in, tokens_out, summary, reason="no_tool_calls")

        # 4) Run every tool call and answer each one with the SAME tool_call_id.
        for call in reply.tool_calls:
            result = dispatch(call, ctx)
            # Budget + gate (T7). Gate events are held back so the trace reads tool_call -> gate.
            held: list[tuple[str, dict[str, Any]]] = []
            output = after_tool(call, result, cfg, ctx, log=lambda event, **f: held.append((event, f)), checks=checks)
            messages.append({"role": "tool", "tool_call_id": call.id, "content": output})
            emit(
                "tool_call",
                step=step,
                name=call.name,
                arguments=call.arguments,
                ok=result.ok,
                latency_ms=result.latency_ms,
                output=output,
            )
            for event, fields in held:
                emit(event, step=step, **fields)
            # 5) A successful finish ends the run; any calls after it in this reply are skipped.
            if call.name == "finish" and result.ok:
                return _end(emit, "finished", step, tokens_in, tokens_out, output, reason="finish_tool")

    # 6) Out of steps: the model never finished.
    summary = f"Stopped after {cfg.max_steps} steps without calling finish."
    return _end(emit, "max_steps", cfg.max_steps, tokens_in, tokens_out, summary)


def _is_rejected_tool_call(err: Exception) -> bool:
    """True when the provider returned HTTP 400 because the model's tool call was invalid.

    Groq checks tool calls on its side and answers 400 'tool call validation failed'
    instead of passing the bad call to us, so the dispatcher never gets to explain it.
    """
    text = str(err).lower()
    return isinstance(err, openai.BadRequestError) and (
        "tool call validation failed" in text
        or "tool_use_failed" in text
        or "failed to parse tool call arguments" in text
    )


def _assistant_message(reply: LLMReply) -> dict[str, Any]:
    """Turn the model's reply back into the Chat Completions message format for the history."""
    message: dict[str, Any] = {"role": "assistant", "content": reply.text}
    if reply.tool_calls:  # only include the key when there are calls; some providers reject []
        message["tool_calls"] = [
            {"id": c.id, "type": "function", "function": {"name": c.name, "arguments": c.arguments}}
            for c in reply.tool_calls
        ]
    return message


def _end(
    emit: EventFn,
    status: Literal["finished", "max_steps", "error"],
    steps: int,
    tokens_in: int,
    tokens_out: int,
    summary: str,
    reason: str | None = None,
) -> RunResult:
    """Log how the run ended and build the RunResult, so every exit path looks the same."""
    emit("run_end", status=status, steps=steps, reason=reason or status, summary=summary)
    return RunResult(status=status, steps=steps, tokens_in=tokens_in, tokens_out=tokens_out, summary=summary)


def new_run_dir(runs_dir: Path) -> Path:
    """A fresh folder per run, named by time, e.g. runs/20261130-142501-123456."""
    return Path(runs_dir) / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
