"""Tests for forge.dispatch: every kind of bad tool call becomes ok=False plus readable text."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from pydantic import BaseModel

from forge.dispatch import ToolResult, dispatch
from forge.llm import ToolCall
from forge.registry import REGISTRY, tool
from forge.tools import Context


@pytest.fixture
def ctx(tmp_path: Path) -> Context:
    (tmp_path / "calc.py").write_text("x = 1\n", encoding="utf-8")
    return Context(workspace=tmp_path)


class NoArgs(BaseModel):
    pass


@pytest.fixture
def crashing_tool() -> Iterator[str]:
    """Register a tool with a bug in it, and remove it again after the test."""

    @tool("buggy", "A tool with a bug, for tests only.", NoArgs)
    def buggy(args: NoArgs, ctx: Context) -> str:
        return {}["missing"]  # raises KeyError

    yield "buggy"
    del REGISTRY["buggy"]


def call(name: str, arguments: str) -> ToolCall:
    return ToolCall(id="call_1", name=name, arguments=arguments)


# ---------- normal case ----------

def test_good_call_runs_the_tool(ctx: Context) -> None:
    result = dispatch(call("read_file", '{"path": "calc.py"}'), ctx)
    assert result == ToolResult(ok=True, output="1| x = 1", latency_ms=result.latency_ms)
    assert result.latency_ms >= 0


def test_empty_arguments_count_as_no_arguments(ctx: Context) -> None:
    result = dispatch(call("list_dir", ""), ctx)
    assert result.ok and "calc.py" in result.output


# ---------- the four kinds of model mistake ----------

def test_unknown_tool_lists_valid_names(ctx: Context) -> None:
    result = dispatch(call("delete_everything", "{}"), ctx)
    assert not result.ok
    assert "unknown tool 'delete_everything'" in result.output
    assert "read_file" in result.output


def test_tool_not_in_allowlist_is_refused(ctx: Context) -> None:
    result = dispatch(call("write_file", '{"path": "a", "content": "b"}'), ctx, allow={"read_file"})
    assert not result.ok
    assert "Valid tools: read_file." in result.output
    assert not (ctx.workspace / "a").exists()


def test_broken_json(ctx: Context) -> None:
    result = dispatch(call("read_file", '{"path": "calc.py"'), ctx)  # missing }
    assert not result.ok
    assert "not valid JSON" in result.output


def test_wrong_types_and_missing_fields(ctx: Context) -> None:
    result = dispatch(call("read_file", '{"start_line": "two"}'), ctx)
    assert not result.ok
    assert "path: Field required" in result.output
    assert "start_line:" in result.output
    assert "https://" not in result.output  # the short form, without Pydantic's links


def test_tool_error_text_reaches_the_model(ctx: Context) -> None:
    result = dispatch(call("read_file", '{"path": "../outside.txt"}'), ctx)
    assert not result.ok
    assert result.output.startswith("Error: Path '../outside.txt' is outside the workspace")


# ---------- our bugs and limits ----------

def test_crashing_tool_becomes_error_text(ctx: Context, crashing_tool: str) -> None:
    result = dispatch(call(crashing_tool, "{}"), ctx)
    assert not result.ok
    assert "crashed with KeyError" in result.output


def test_timeout_becomes_error_text(tmp_path: Path) -> None:
    (tmp_path / "test_slow.py").write_text(
        "import time\n\ndef test_slow():\n    time.sleep(30)\n", encoding="utf-8"
    )
    result = dispatch(call("run_tests", "{}"), Context(workspace=tmp_path, command_timeout=1))
    assert not result.ok
    assert "did not finish within 1 seconds" in result.output
    # About the 1s timeout; Windows timers can fire a few ms early (seen: 993 ms), so allow slack.
    assert result.latency_ms >= 900
