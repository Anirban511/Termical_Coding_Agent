"""Tests for forge.gates: the output budget and the automatic test gate."""

import json
from pathlib import Path
from typing import Any

import pytest

from forge.dispatch import ToolResult, dispatch
from forge.gates import _parse, after_tool, truncate
from forge.llm import LLMReply, ToolCall
from forge.loop import RunConfig, run
from forge.tools import Context
from forge.trace import Tracer

FAILING_TEST = "from calc import add\n\ndef test_add():\n    assert add(2, 3) == 5\n"


@pytest.fixture
def ws(tmp_path: Path) -> Path:
    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / "calc.py").write_text("def add(a, b):\n    return a + b + 1\n", encoding="utf-8")
    (workspace / "test_calc.py").write_text(FAILING_TEST, encoding="utf-8")
    return workspace


def cfg_for(ws: Path, **kw: Any) -> RunConfig:
    return RunConfig(workspace=ws, runs_dir=ws.parent / "runs", **kw)


def call(name: str, **args: Any) -> ToolCall:
    return ToolCall(id="c1", name=name, arguments=json.dumps(args))


def edit(ws: Path, old: str, new: str) -> tuple[ToolCall, ToolResult]:
    c = call("edit_file", path="calc.py", old_text=old, new_text=new)
    return c, dispatch(c, Context(workspace=ws))


# ---------- budget: truncate ----------

def test_short_text_is_unchanged() -> None:
    assert truncate("hello", 5) == "hello"
    assert truncate("", 10) == ""


def test_long_text_keeps_head_and_tail() -> None:
    text = "".join(f"line {i}\n" for i in range(1000))  # ~8,890 characters
    out = truncate(text, 1000)
    assert out.startswith(text[:600])  # first 60% of the budget from the start
    assert out.endswith(text[-400:])  # last 40% from the end, where errors usually are
    assert f"[... {len(text) - 1000} characters cut ...]" in out
    assert out.splitlines()[0] == "line 0" and out.splitlines()[-1] == "line 999"
    assert len(out) < 1100  # about the budget, plus the short marker


def test_bad_limit_is_our_bug() -> None:
    with pytest.raises(ValueError):
        truncate("abc", 0)


# ---------- gate: parsing pytest output ----------

def test_parse_counts_and_failing_names() -> None:
    output = (
        "FAILED test_a.py::test_one - assert 1 == 2\n"
        "FAILED tests/test_b.py::TestX::test_two - KeyError\n"
        "2 failed, 4 passed in 0.12s\n"
    )
    gate = _parse(output)
    assert (gate.passed, gate.failed, gate.errors) == (4, 2, 0)
    assert gate.line == "GATE: 4 passed, 2 failed (test_one, test_two)"


def test_parse_errors_and_name_limit() -> None:
    names = "".join(f"FAILED t.py::test_{i} - x\n" for i in range(5))
    gate = _parse(names + "5 failed, 1 error in 1.0s\n")
    assert gate.line == "GATE: 0 passed, 5 failed, 1 errors (test_0, test_1, test_2, +2 more)"


def test_parse_unreadable_output() -> None:
    assert _parse("something odd happened").line == "GATE: could not read the test results"


# ---------- gate: after_tool, with real pytest runs ----------

def test_gate_line_after_a_successful_edit(ws: Path) -> None:
    c, result = edit(ws, "def add(a, b):", "def add(a, b):  # still wrong")
    out = after_tool(c, result, cfg_for(ws), Context(workspace=ws))
    assert out.startswith("Edited calc.py")
    assert out.endswith("GATE: 0 passed, 1 failed (test_add)")

    c, result = edit(ws, "a + b + 1", "a + b")
    assert after_tool(c, result, cfg_for(ws), Context(workspace=ws)).endswith("GATE: 1 passed, 0 failed")


def test_no_gate_line_when_gates_are_off(ws: Path) -> None:
    c, result = edit(ws, "a + b + 1", "a + b")
    assert "GATE" not in after_tool(c, result, cfg_for(ws, gates=False), Context(workspace=ws))


def test_no_gate_for_reads_or_failed_edits(ws: Path) -> None:
    ctx = Context(workspace=ws)
    read = call("read_file", path="calc.py")
    assert "GATE" not in after_tool(read, dispatch(read, ctx), cfg_for(ws), ctx)
    c, result = edit(ws, "not in the file", "x")
    assert not result.ok
    assert "GATE" not in after_tool(c, result, cfg_for(ws), ctx)


def test_gate_line_survives_truncation(ws: Path) -> None:
    ctx = Context(workspace=ws)
    c = call("write_file", path="big.txt", content="x")
    long_ok = ToolResult(ok=True, output="y" * 10_000, latency_ms=1)
    out = after_tool(c, long_ok, cfg_for(ws, output_budget=500), ctx)
    assert "characters cut" in out
    assert out.endswith("GATE: 0 passed, 1 failed (test_add)")


def test_gate_with_no_tests(tmp_path: Path) -> None:
    ctx = Context(workspace=tmp_path)
    c = call("write_file", path="a.py", content="x = 1\n")
    out = after_tool(c, dispatch(c, ctx), cfg_for(tmp_path), ctx)
    assert out.endswith("GATE: no tests found")


# ---------- gate inside the loop: model sees it, trace records it ----------

class Script:
    def __init__(self, replies: list[LLMReply]) -> None:
        self.replies = replies
        self.seen: list[list[dict[str, Any]]] = []

    def __call__(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> LLMReply:
        self.seen.append([dict(m) for m in messages])
        return self.replies.pop(0)


def test_loop_feeds_gate_to_model_and_traces_it(ws: Path, tmp_path: Path) -> None:
    fake = Script(
        [
            LLMReply(text=None, tool_calls=[call("edit_file", path="calc.py", old_text="a + b + 1", new_text="a + b")]),
            LLMReply(text=None, tool_calls=[call("finish", summary="fixed")]),
        ]
    )
    tracer = Tracer(tmp_path / "trace")
    result = run("Fix add", cfg_for(ws), chat_fn=fake, tracer=tracer)

    assert result.status == "finished"
    assert fake.seen[1][-1]["content"].endswith("GATE: 1 passed, 0 failed")
    records = [json.loads(x) for x in tracer.path.read_text(encoding="utf-8").splitlines()]
    events = [r["event"] for r in records]
    assert events.index("gate") == events.index("tool_call") + 1  # gate logged right after its tool
    gate = next(r for r in records if r["event"] == "gate")
    assert (gate["passed"], gate["failed"], gate["step"]) == (1, 0, 1)
