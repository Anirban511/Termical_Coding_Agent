"""Tests for forge.trace: one JSON line per event, and a summary that adds up correctly."""

import json
from pathlib import Path

import pytest

from forge.trace import Tracer


def read_lines(tracer: Tracer) -> list[dict]:
    return [json.loads(line) for line in tracer.path.read_text(encoding="utf-8").splitlines()]


# ---------- normal case: the T5 "done when" check ----------

def test_three_events_add_up(tmp_path: Path) -> None:
    tracer = Tracer(tmp_path)
    tracer.log("llm_call", tokens_in=100, tokens_out=20)
    tracer.log("tool_call", name="read_file", ok=True, latency_ms=3)
    tracer.log("tool_call", name="edit_file", ok=False, latency_ms=1)
    summary = tracer.summary()
    assert {k: v for k, v in summary.items() if k != "total_ms"} == {
        "steps": 1,
        "tool_calls": 2,
        "errors": 1,
        "tokens_in": 100,
        "tokens_out": 20,
    }
    assert isinstance(summary["total_ms"], int) and summary["total_ms"] >= 0


def test_each_event_is_one_json_line_with_time_and_name(tmp_path: Path) -> None:
    tracer = Tracer(tmp_path)
    tracer.log("run_start", task="fix the bug")
    tracer.log("tool_call", name="read_file", ok=True, output="line 1\nline 2\nline 3")
    records = read_lines(tracer)
    assert len(records) == 2  # the 3-line output did NOT add lines to the file
    assert records[0]["event"] == "run_start" and records[0]["task"] == "fix the bug"
    assert records[1]["output"] == "line 1\nline 2\nline 3"
    assert all(r["ts"].endswith("+00:00") for r in records)  # UTC timestamps


# ---------- bad input ----------

def test_values_json_cannot_store_become_text(tmp_path: Path) -> None:
    tracer = Tracer(tmp_path)
    tracer.log("run_start", workspace=Path("examples/toy_bug"))
    assert read_lines(tracer)[0]["workspace"] in ("examples/toy_bug", "examples\\toy_bug")


def test_reserved_field_names_are_refused(tmp_path: Path) -> None:
    tracer = Tracer(tmp_path)
    with pytest.raises(ValueError, match="reserved"):
        tracer.log("llm_call", ts="yesterday")  # would overwrite the real timestamp
    # `event=` cannot even reach our check: Python refuses it, since it is log()'s own parameter.
    with pytest.raises(TypeError):
        tracer.log("llm_call", event="oops")  # type: ignore[misc]
    assert not tracer.path.exists()  # nothing half-written


def test_error_events_count_as_errors(tmp_path: Path) -> None:
    tracer = Tracer(tmp_path)
    tracer.log("error", message="model returned nothing")
    tracer.log("gate", passed=3, failed=0)  # written, not counted
    assert tracer.summary()["errors"] == 1
    assert tracer.summary()["steps"] == 0


# ---------- limits: folders and appending ----------

def test_creates_missing_folder_and_appends(tmp_path: Path) -> None:
    run_dir = tmp_path / "runs" / "run-1"
    Tracer(run_dir).log("run_start")
    Tracer(run_dir).log("run_end")  # a second tracer must add to the file, not replace it
    assert [r["event"] for r in read_lines(Tracer(run_dir))] == ["run_start", "run_end"]
