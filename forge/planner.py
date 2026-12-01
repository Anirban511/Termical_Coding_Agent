"""Plan mode: the model writes a short plan first, then Forge runs each step.

Why this module exists: in ReAct mode the model picks one action at a time and can wander.
In plan mode it must commit to a plan up front (checkable JSON, shown to the user), and each
step runs as its own small ReAct loop with a small step limit. If a step fails, we ask for a
new plan ONCE, telling the model what was done and what failed, then carry on.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Annotated, Any

from pydantic import BaseModel, Field, ValidationError

from forge.checks import snapshot_workspace
from forge.dispatch import dispatch
from forge.gates import truncate
from forge.llm import LLMReply, ToolCall, chat
from forge.loop import ChatFn, EventFn, RunConfig, RunResult, new_run_dir, run
from forge.registry import openai_schemas
from forge.tools import Context
from forge.trace import Tracer

MAX_PLAN_STEPS = 8  # longer plans go stale: later steps were written before anything was learned
STEP_MAX_STEPS = 8  # model calls allowed for ONE plan step
LISTING_BUDGET = 2000  # characters of file listing shown to the planner
SUMMARY_BUDGET = 500  # characters kept from each finished step's summary
DONE_MARK = "TASK DONE"  # a step's finish summary starting with this ends the whole plan early

PLAN_PROMPT = """You are the planner for Forge, a coding agent. The agent works inside a code \
folder using only these tools: {tools}.
Write a short plan for the task: 1 to 8 steps, as few as the task needs. Each step is a goal \
in plain words (e.g. "Find why test_add fails"), NOT a tool name: the agent picks the tools. \
No "if needed" steps. The last step should check the work with run_tests.
Reply with JSON only, no other text, in exactly this shape:
{{"steps": ["first step", "second step"]}}"""


class Plan(BaseModel):
    """The shape the planner must return. Pydantic checks it, so a bad plan is caught at once."""

    steps: list[Annotated[str, Field(min_length=1)]] = Field(min_length=1, max_length=MAX_PLAN_STEPS)


class PlanError(Exception):
    """The model did not return a valid plan, even after one retry."""


def make_plan(task: str, ctx: Context, *, chat_fn: ChatFn = chat, notes: str = "") -> Plan:
    """Ask the model for a plan as JSON and validate it; retry once with the exact error.

    Why JSON + Pydantic: Forge must loop over the steps, so they must be machine-readable.
    Why one retry: told the exact error, a model usually fixes its JSON on the next try;
    more retries rarely help and only cost tokens.
    `notes` carries extra context for re-planning (what was done, what failed).
    """
    names = ", ".join(s["function"]["name"] for s in openai_schemas())
    listing = dispatch(ToolCall(id="plan-list", name="list_dir", arguments="{}"), ctx).output
    user = f"Task: {task}\n\nFiles in the workspace:\n{truncate(listing, LISTING_BUDGET)}"
    if notes:
        user += f"\n\n{notes}"
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": PLAN_PROMPT.format(tools=names)},
        {"role": "user", "content": user},
    ]
    for attempt in (1, 2):
        text = chat_fn(messages, []).text or ""  # no tools offered: we want plain JSON text
        try:
            return Plan.model_validate_json(_json_part(text))
        except ValidationError as err:
            problem = "; ".join(e["msg"] for e in err.errors()[:3])
            if attempt == 2:
                raise PlanError(f"no valid plan after 2 tries: {problem}") from err
            messages.append({"role": "assistant", "content": text})
            messages.append(
                {
                    "role": "user",
                    "content": f'That was not a valid plan ({problem}). '
                    f'Reply with JSON only, like {{"steps": ["..."]}}.',
                }
            )
    raise AssertionError("unreachable")  # the loop always returns or raises


def _json_part(text: str) -> str:
    """Cut out the {...} part. Models often wrap JSON in ```json fences or add a sentence."""
    start, end = text.find("{"), text.rfind("}")
    return text[start : end + 1] if start != -1 and end > start else text


@dataclass
class _Totals:
    """Model calls and tokens across planning AND every step, for the final RunResult."""

    calls: int = 0
    tokens_in: int = 0
    tokens_out: int = 0

    def add(self, calls: int, tokens_in: int, tokens_out: int) -> None:
        self.calls += calls
        self.tokens_in += tokens_in
        self.tokens_out += tokens_out


def run_plan(
    task: str,
    cfg: RunConfig,
    *,
    chat_fn: ChatFn = chat,
    tracer: Tracer | None = None,
    on_event: EventFn | None = None,
) -> RunResult:
    """Plan, then run each step as a small ReAct loop; re-plan once if a step fails.

    cfg.max_steps stays a hard limit on ALL model calls (planning + every step together).
    """
    ctx = Context(workspace=cfg.workspace)
    tracer = tracer or Tracer(new_run_dir(cfg.runs_dir))
    totals = _Totals()
    baseline = snapshot_workspace(ctx.workspace) if cfg.repo_map else None

    def emit(event: str, **fields: Any) -> None:
        tracer.log(event, **fields)
        if on_event is not None:
            on_event(event, **fields)

    def planner_chat(messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> LLMReply:
        """The normal chat_fn, plus counting and tracing, so planning calls are not invisible."""
        reply = chat_fn(messages, tools)
        totals.add(1, reply.tokens_in, reply.tokens_out)
        emit("llm_call", step="plan", tokens_in=reply.tokens_in, tokens_out=reply.tokens_out,
             text=reply.text, tool_calls=[c.name for c in reply.tool_calls])
        return reply

    def end(status: Any, summary: str) -> RunResult:
        emit("plan_end", status=status, steps=totals.calls, summary=summary)
        return RunResult(status, totals.calls, totals.tokens_in, totals.tokens_out, summary)

    def new_plan(notes: str = "") -> Plan | RunResult:
        """A Plan, or a finished RunResult if planning failed (bad JSON twice, LLM error)."""
        try:
            plan = make_plan(task, ctx, chat_fn=planner_chat, notes=notes)
        except Exception as err:  # same rule as the loop: a failed LLM call ends the run cleanly
            return end("error", f"Planning failed: {type(err).__name__}: {err}")
        emit("plan", steps=plan.steps, replan=bool(notes))
        return plan

    plan = new_plan()
    if isinstance(plan, RunResult):
        return plan
    steps, done, replanned, i = list(plan.steps), [], False, 0

    while i < len(steps):
        left = cfg.max_steps - totals.calls
        if left <= 0:
            return end("max_steps", f"Used all {cfg.max_steps} model calls at plan step {i + 1}.")
        step_cfg = replace(cfg, max_steps=min(STEP_MAX_STEPS, left))
        result = run(_step_task(task, steps, i, done), step_cfg, chat_fn=chat_fn, tracer=tracer,
                     on_event=on_event, baseline=baseline)
        totals.add(result.steps, result.tokens_in, result.tokens_out)

        if result.status == "finished":
            if result.summary.strip().lstrip("*_ ").upper().startswith(DONE_MARK):  # allow **bold**
                # The plan is fixed in advance but the work can go faster; skip the stale steps.
                return end("finished", result.summary)
            done.append(f"{steps[i]} -> {truncate(result.summary, SUMMARY_BUDGET)}")
            i += 1
            continue

        # The step failed (hit its step limit or an LLM error).
        if replanned or totals.calls >= cfg.max_steps:
            return end(result.status, f"Plan step failed: {steps[i]}. {result.summary}")
        replanned = True
        notes = (
            "Done so far:\n" + ("\n".join(f"- {d}" for d in done) or "- nothing")
            + f"\nThis step failed: {steps[i]} ({truncate(result.summary, SUMMARY_BUDGET)})"
            + "\nPlan ONLY the remaining work, and avoid what failed."
        )
        plan = new_plan(notes)
        if isinstance(plan, RunResult):
            return plan
        steps, i = list(plan.steps), 0

    return end("finished", done[-1] if done else "The plan had no steps.")


def _step_task(task: str, steps: list[str], i: int, done: list[str]) -> str:
    """The user message for one step: the big picture, what is done, and the ONE step to do.

    Each step starts a fresh conversation, so this text is all it knows about earlier steps.
    """
    plan_text = "\n".join(f"{n}. {s}" for n, s in enumerate(steps, 1))
    done_text = "\n".join(f"- {d}" for d in done) or "- nothing yet"
    return (
        f"Overall task: {task}\n\nPlan:\n{plan_text}\n\nDone so far:\n{done_text}\n\n"
        f"Now do ONLY step {i + 1}: {steps[i]}\n"
        "If earlier steps already did this step's work, call finish at once and say so.\n"
        f"If the OVERALL task is already complete, call finish with a summary starting {DONE_MARK}.\n"
        "When this step is done, call finish with a short summary of what you did and found."
    )
