"""Tests for forge.planner with a FAKE model: scripted plans and step replies, no network."""

import json
from pathlib import Path

import pytest

from forge.llm import LLMReply
from forge.loop import RunConfig
from forge.planner import Plan, PlanError, make_plan, run_plan
from forge.tools import Context
from forge.trace import Tracer
from tests.test_loop import FakeChat, act


def says(text: str) -> LLMReply:
    """A scripted reply with text only (what the planner should get)."""
    return LLMReply(text=text, tool_calls=[], tokens_in=50, tokens_out=20)


def plan_json(*steps: str) -> LLMReply:
    return says(json.dumps({"steps": list(steps)}))


@pytest.fixture
def ws(tmp_path: Path) -> Path:
    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / "calc.py").write_text("def add(a, b):\n    return a + b + 1\n", encoding="utf-8")
    return workspace


@pytest.fixture
def cfg(ws: Path, tmp_path: Path) -> RunConfig:
    return RunConfig(workspace=ws, runs_dir=tmp_path / "runs", gates=False, mode="plan")


# ---------- make_plan: JSON in, validated Plan out ----------

def test_make_plan_returns_validated_steps(ws: Path) -> None:
    fake = FakeChat([plan_json("read calc.py", "fix add")])
    plan = make_plan("Fix add", Context(workspace=ws), chat_fn=fake)
    assert plan.steps == ["read calc.py", "fix add"]
    assert fake.tools_seen[0] == []  # the planner is offered no tools
    assert "calc.py" in fake.seen[0][-1]["content"]  # it was shown the file listing


def test_make_plan_accepts_json_in_a_code_fence(ws: Path) -> None:
    fenced = says('Here is the plan:\n```json\n{"steps": ["fix it"]}\n```')
    assert make_plan("x", Context(workspace=ws), chat_fn=FakeChat([fenced])).steps == ["fix it"]


def test_broken_json_is_retried_once_with_the_error(ws: Path) -> None:
    fake = FakeChat([says("1. read 2. fix"), plan_json("fix it")])
    plan = make_plan("x", Context(workspace=ws), chat_fn=fake)
    assert plan.steps == ["fix it"]
    retry = fake.seen[1][-1]
    assert retry["role"] == "user" and "not a valid plan" in retry["content"]


def test_broken_twice_raises_plan_error(ws: Path) -> None:
    fake = FakeChat([says("no json"), says("still no json")])
    with pytest.raises(PlanError):
        make_plan("x", Context(workspace=ws), chat_fn=fake)
    assert len(fake.seen) == 2  # exactly one retry, never more


@pytest.mark.parametrize("steps", [[], [f"s{i}" for i in range(9)], [""]])
def test_plan_shape_is_enforced(steps: list[str]) -> None:
    with pytest.raises(ValueError):  # pydantic's ValidationError is a ValueError
        Plan(steps=steps)


# ---------- run_plan: the T9 "done when" check ----------

def test_two_step_plan_runs_each_step_and_finishes(cfg: RunConfig, ws: Path, tmp_path: Path) -> None:
    fake = FakeChat(
        [
            plan_json("read calc.py", "fix the off-by-one in add"),
            act("c1", "read_file", path="calc.py"),  # step 1
            act("c2", "finish", summary="add returns a + b + 1"),
            act("c3", "edit_file", path="calc.py", old_text="a + b + 1", new_text="a + b"),  # step 2
            act("c4", "finish", summary="fixed add"),
        ]
    )
    tracer = Tracer(tmp_path / "trace")
    result = run_plan("Fix add", cfg, chat_fn=fake, tracer=tracer)

    assert (result.status, result.steps, result.summary) == ("finished", 5, "fix the off-by-one in add -> fixed add")
    assert (result.tokens_in, result.tokens_out) == (50 + 4 * 100, 20 + 4 * 10)
    assert "return a + b\n" in (ws / "calc.py").read_text(encoding="utf-8")

    step2_task = fake.seen[3][1]["content"]  # first request of step 2: system, then this user message
    assert "Now do ONLY step 2: fix the off-by-one in add" in step2_task
    assert "add returns a + b + 1" in step2_task  # step 1's summary is passed forward

    events = [json.loads(x)["event"] for x in tracer.path.read_text(encoding="utf-8").splitlines()]
    assert events[:2] == ["llm_call", "plan"] and events[-1] == "plan_end"
    assert tracer.summary()["steps"] == 5  # planning calls are counted too


def test_task_done_marker_skips_the_remaining_steps(cfg: RunConfig) -> None:
    fake = FakeChat([plan_json("fix it", "check it", "check again"), act("c1", "finish", summary="TASK DONE: fixed")])
    result = run_plan("Task", cfg, chat_fn=fake)
    assert (result.status, result.steps, result.summary) == ("finished", 2, "TASK DONE: fixed")
    assert "TASK DONE" in fake.seen[1][1]["content"]  # each step is told about the marker


def test_task_done_marker_in_markdown_bold_still_counts(cfg: RunConfig) -> None:
    fake = FakeChat([plan_json("a", "b"), act("c1", "finish", summary="**TASK DONE**. Fixed.")])
    assert run_plan("Task", cfg, chat_fn=fake).steps == 2  # step "b" never ran


def test_failed_step_replans_once_then_continues(cfg: RunConfig, tmp_path: Path) -> None:
    fake = FakeChat(
        [
            plan_json("do a"),
            ConnectionError("network blip"),  # step "do a" fails
            plan_json("do b"),  # re-plan
            act("c1", "finish", summary="did b"),
        ]
    )
    tracer = Tracer(tmp_path / "trace")
    result = run_plan("Task", cfg, chat_fn=fake, tracer=tracer)
    assert (result.status, result.summary) == ("finished", "do b -> did b")
    assert "This step failed: do a" in fake.seen[2][-1]["content"]  # the re-plan request says why
    plans = [json.loads(x) for x in tracer.path.read_text(encoding="utf-8").splitlines()]
    assert [p["replan"] for p in plans if p["event"] == "plan"] == [False, True]


def test_second_failure_stops_without_a_third_plan(cfg: RunConfig) -> None:
    fake = FakeChat([plan_json("a"), ConnectionError("x"), plan_json("b"), ConnectionError("y")])
    result = run_plan("Task", cfg, chat_fn=fake)
    assert result.status == "error" and "Plan step failed: b" in result.summary
    assert len(fake.seen) == 4


def test_planning_failure_ends_with_error(cfg: RunConfig) -> None:
    result = run_plan("Task", cfg, chat_fn=FakeChat([says("nope"), says("nope")]))
    assert result.status == "error" and result.summary.startswith("Planning failed: PlanError")


def test_max_steps_caps_all_model_calls(cfg: RunConfig) -> None:
    cfg.max_steps = 3
    fake = FakeChat([plan_json("look around", "fix")] + [act("c", "list_dir")] * 10)
    result = run_plan("Task", cfg, chat_fn=fake)
    assert result.status == "max_steps"
    assert len(fake.seen) == 3  # 1 planning call + 2 in step 1, then no budget left to re-plan
