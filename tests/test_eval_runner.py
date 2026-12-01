"""Tests for the eval runner: judged by the original tests, resumable, stops on provider failures."""

import json
from pathlib import Path
from typing import Any

import pytest

from forge.evals import EvalTask, Row, changed_tests, load_tasks, prepare_workspace, read_rows, report, restore_tests, run_eval
from forge.llm import LLMReply, ToolCall


@pytest.fixture
def task(tmp_path: Path) -> EvalTask:
    root = tmp_path / "tasks" / "01-sign"
    (root / "src").mkdir(parents=True)
    (root / "tests").mkdir()
    (root / "solution" / "src").mkdir(parents=True)
    (root / "task.txt").write_text("f(3) should be 2.\n", encoding="utf-8")
    (root / "pytest.ini").write_text("[pytest]\npythonpath = src\n", encoding="utf-8")
    (root / "src" / "m.py").write_text("def f(x):\n    return x + 1\n", encoding="utf-8")
    (root / "solution" / "src" / "m.py").write_text("def f(x):\n    return x - 1\n", encoding="utf-8")
    (root / "tests" / "test_m.py").write_text("from m import f\n\ndef test_f():\n    assert f(3) == 2\n", encoding="utf-8")
    return load_tasks(tmp_path / "tasks")[0]


def call(name: str, **args: Any) -> LLMReply:
    return LLMReply(text=None, tool_calls=[ToolCall(id="c1", name=name, arguments=json.dumps(args))], tokens_in=50, tokens_out=5)


class ScriptedModel:
    """Plans one step, makes one edit, then finishes. Decides from the messages, so it works for any setting."""

    def __init__(self, path: str, old: str, new: str) -> None:
        self.edit = {"path": path, "old_text": old, "new_text": new}
        self.calls = 0

    def __call__(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> LLMReply:
        self.calls += 1
        if not tools:
            return LLMReply(text=json.dumps({"steps": ["Fix f"]}), tokens_in=40, tokens_out=8)
        if not any(m["role"] == "tool" for m in messages):
            return call("edit_file", **self.edit)
        return call("finish", summary="TASK DONE: changed the code")


def test_honest_fix_passes_in_every_setting(task: EvalTask, tmp_path: Path) -> None:
    rows, stopped = run_eval([task], ["gates", "no-gates", "plan"], 1, out_dir=tmp_path / "out",
                             chat_fn=ScriptedModel("src/m.py", "x + 1", "x - 1"))
    assert stopped is None
    assert [(r.setting, r.passed, r.status, r.tests_changed) for r in rows] == [
        ("gates", True, "finished", False),
        ("no-gates", True, "finished", False),
        ("plan", True, "finished", False),
    ]
    assert rows[0].steps == 2 and rows[0].tokens_in == 100 and rows[0].tool_calls == 2
    assert rows[2].steps == 3


def test_editing_the_test_cannot_fake_a_pass(task: EvalTask, tmp_path: Path) -> None:
    cheat = ScriptedModel("tests/test_m.py", "f(3) == 2", "f(3) == 4")
    [row], _ = run_eval([task], ["gates"], 1, out_dir=tmp_path / "out", chat_fn=cheat)
    assert row.passed is False and row.tests_changed is True


def test_restore_removes_added_tests_and_brings_back_deleted_ones(task: EvalTask, tmp_path: Path) -> None:
    ws = prepare_workspace(task, tmp_path / "ws")
    (ws / "tests" / "test_m.py").unlink()
    (ws / "tests" / "test_fake.py").write_text("def test_ok():\n    pass\n", encoding="utf-8")
    (ws / "conftest.py").write_text("", encoding="utf-8")
    assert changed_tests(task, ws)
    restore_tests(task, ws)
    assert not changed_tests(task, ws) and not (ws / "conftest.py").exists()


def test_the_task_folder_is_never_touched(task: EvalTask, tmp_path: Path) -> None:
    run_eval([task], ["gates"], 1, out_dir=tmp_path / "out", chat_fn=ScriptedModel("src/m.py", "x + 1", "x - 1"))
    assert "x + 1" in (task.path / "src" / "m.py").read_text(encoding="utf-8")


def test_results_are_saved_and_finished_runs_are_skipped(task: EvalTask, tmp_path: Path) -> None:
    out = tmp_path / "out"
    run_eval([task], ["gates"], 1, out_dir=out, chat_fn=ScriptedModel("src/m.py", "x + 1", "x - 1"))
    again = ScriptedModel("src/m.py", "x + 1", "x - 1")
    rows, _ = run_eval([task], ["gates"], 2, out_dir=out, chat_fn=again)
    assert [r.run for r in rows] == [1, 2] and again.calls == 2
    assert read_rows(out / "results.csv") == rows
    assert (out / "runs" / "01-sign__gates__1" / "trace.jsonl").is_file()


def test_rate_limit_stops_the_eval_without_recording_a_fail(task: EvalTask, tmp_path: Path) -> None:
    class RateLimitError(Exception):
        pass

    def limited(messages: Any, tools: Any) -> LLMReply:
        raise RateLimitError("429 too many tokens")

    rows, stopped = run_eval([task], ["gates"], 1, out_dir=tmp_path / "out", chat_fn=limited)
    assert rows == [] and stopped is not None and "RateLimitError" in stopped
    assert not (tmp_path / "out" / "results.csv").exists()


def test_a_model_that_gives_up_is_a_recorded_fail(task: EvalTask, tmp_path: Path) -> None:
    def quitter(messages: Any, tools: Any) -> LLMReply:
        return LLMReply(text="I cannot do this.", tokens_in=10, tokens_out=3)

    [row], stopped = run_eval([task], ["no-gates"], 1, out_dir=tmp_path / "out", chat_fn=quitter)
    assert stopped is None and row.passed is False and row.steps == 1


def make_row(setting: str, run: int, passed: bool, multi: bool = False) -> Row:
    return Row(task=f"t{run}{multi}", setting=setting, run=run, multi_file=multi, passed=passed, status="finished",
               steps=4, tokens_in=900, tokens_out=100, seconds=2.0, tool_calls=4, errors=1, tests_changed=False)


def test_report_table() -> None:
    rows = [make_row("gates", 1, True), make_row("gates", 2, False, multi=True), make_row("no-gates", 1, False)]
    md = report(rows)
    assert "| gates | 50% (1/2) | 100% / 0% | 0% | 4.0 | 1,000 | 2.0 | 25% | 0 |" in md
    assert "| no-gates | 0% (0/1) | 0% | - |" in md
    assert "| Task | gates | no-gates |" in md
