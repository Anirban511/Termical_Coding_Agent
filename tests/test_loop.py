"""Tests for forge.loop with a FAKE model: scripted replies, no network, no API key."""

import copy
import json
from pathlib import Path
from typing import Any

import openai
import pytest

from forge.llm import LLMReply, ToolCall
from forge.loop import RunConfig, run
from forge.trace import Tracer


class FakeChat:
    """Plays back scripted replies. Records a COPY of the messages it was sent each time."""

    def __init__(self, replies: list[LLMReply | Exception], repeat_last: bool = False) -> None:
        self.replies = list(replies)
        self.repeat_last = repeat_last
        self.seen: list[list[dict[str, Any]]] = []
        self.tools_seen: list[list[dict[str, Any]]] = []

    def __call__(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> LLMReply:
        self.seen.append(copy.deepcopy(messages))  # the loop keeps appending to the same list
        self.tools_seen.append(tools)
        item = self.replies[0] if (self.repeat_last and len(self.replies) == 1) else self.replies.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def act(call_id: str, name: str, **args: Any) -> LLMReply:
    """A scripted reply that asks for one tool call."""
    return LLMReply(
        text=None,
        tool_calls=[ToolCall(id=call_id, name=name, arguments=json.dumps(args))],
        tokens_in=100,
        tokens_out=10,
    )


@pytest.fixture
def ws(tmp_path: Path) -> Path:
    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / "calc.py").write_text("def add(a, b):\n    return a + b + 1\n", encoding="utf-8")
    return workspace


@pytest.fixture
def cfg(ws: Path, tmp_path: Path) -> RunConfig:
    return RunConfig(workspace=ws, runs_dir=tmp_path / "runs")


# ---------- the T6 "done when" checks ----------

def test_read_edit_finish_ends_finished_in_three_steps(cfg: RunConfig, ws: Path) -> None:
    fake = FakeChat(
        [
            act("c1", "read_file", path="calc.py"),
            act("c2", "edit_file", path="calc.py", old_text="a + b + 1", new_text="a + b"),
            act("c3", "finish", summary="Fixed off-by-one in add."),
        ]
    )
    result = run("Fix add", cfg, chat_fn=fake)

    assert result.status == "finished"
    assert result.steps == 3
    assert result.summary == "Fixed off-by-one in add."
    assert (result.tokens_in, result.tokens_out) == (300, 30)
    assert "return a + b\n" in (ws / "calc.py").read_text(encoding="utf-8")  # the edit really happened


def test_model_that_never_stops_hits_max_steps(cfg: RunConfig) -> None:
    cfg.max_steps = 4
    fake = FakeChat([act("c1", "list_dir")], repeat_last=True)
    result = run("Loop forever", cfg, chat_fn=fake)
    assert result.status == "max_steps"
    assert result.steps == 4
    assert len(fake.seen) == 4  # exactly max_steps model calls, never more


# ---------- what the model is sent ----------

def test_history_links_each_tool_result_to_its_call_id(cfg: RunConfig) -> None:
    fake = FakeChat([act("call_A", "read_file", path="calc.py"), act("call_B", "finish", summary="done")])
    run("Read it", cfg, chat_fn=fake)

    second_request = fake.seen[1]
    assert [m["role"] for m in second_request] == ["system", "user", "assistant", "tool"]
    assistant, tool_msg = second_request[2], second_request[3]
    assert assistant["tool_calls"][0]["id"] == "call_A"
    assert assistant["tool_calls"][0]["function"]["name"] == "read_file"
    assert tool_msg["tool_call_id"] == "call_A"
    assert "2|     return a + b + 1" in tool_msg["content"]
    assert "finish" in [t["function"]["name"] for t in fake.tools_seen[0]]  # the menu was sent


def test_bad_tool_call_is_fed_back_and_the_run_continues(cfg: RunConfig) -> None:
    fake = FakeChat([act("c1", "delete_everything"), act("c2", "finish", summary="gave up safely")])
    result = run("Try something", cfg, chat_fn=fake)
    assert result.status == "finished"
    error_msg = fake.seen[1][-1]
    assert error_msg["role"] == "tool" and error_msg["content"].startswith("Error: unknown tool")


# ---------- the other ways to stop ----------

def test_reply_without_tool_calls_finishes_with_its_text(cfg: RunConfig) -> None:
    fake = FakeChat([LLMReply(text="Nothing to do here.", tool_calls=[], tokens_in=5, tokens_out=4)])
    result = run("Hello", cfg, chat_fn=fake)
    assert (result.status, result.steps, result.summary) == ("finished", 1, "Nothing to do here.")


def test_llm_failure_ends_with_error_status(cfg: RunConfig) -> None:
    fake = FakeChat([act("c1", "list_dir"), ConnectionError("network down")])
    result = run("Anything", cfg, chat_fn=fake)
    assert result.status == "error"
    assert result.steps == 2
    assert "ConnectionError: network down" in result.summary


class RejectedToolCall(openai.BadRequestError):
    """Shaped like Groq's 400 for an invented tool, without building a real HTTP response."""

    def __init__(self) -> None:
        Exception.__init__(
            self,
            "Error code: 400 - Tool call validation failed: attempted to call tool "
            "'repo_browser.search' which was not in request.tools",
        )


def test_provider_rejected_tool_call_costs_a_step_not_the_run(cfg: RunConfig) -> None:
    fake = FakeChat([RejectedToolCall(), act("c1", "finish", summary="done")])
    result = run("Anything", cfg, chat_fn=fake)
    assert (result.status, result.steps) == ("finished", 2)
    hint = fake.seen[1][-1]
    assert hint["role"] == "user" and "Only these tools exist: read_file" in hint["content"]


def test_invalid_json_arguments_rejected_by_provider_cost_a_step_not_the_run(cfg: RunConfig) -> None:
    class BadJson(openai.BadRequestError):
        def __init__(self) -> None:
            Exception.__init__(self, "Error code: 400 - Failed to parse tool call arguments as JSON")

    fake = FakeChat([BadJson(), act("c1", "finish", summary="done")])
    assert run("Anything", cfg, chat_fn=fake).status == "finished"
    assert "valid JSON" in fake.seen[1][-1]["content"]


def test_rejected_tool_calls_still_stop_at_max_steps(cfg: RunConfig) -> None:
    cfg.max_steps = 3
    fake = FakeChat([RejectedToolCall()], repeat_last=True)
    assert run("Anything", cfg, chat_fn=fake).status == "max_steps"
    assert len(fake.seen) == 3


def test_other_bad_requests_still_end_the_run(cfg: RunConfig) -> None:
    class OtherBadRequest(openai.BadRequestError):
        def __init__(self) -> None:
            Exception.__init__(self, "Error code: 400 - model not found")

    result = run("Anything", cfg, chat_fn=FakeChat([OtherBadRequest()]))
    assert result.status == "error"


def test_finish_stops_immediately_and_skips_later_calls(cfg: RunConfig, ws: Path) -> None:
    reply = LLMReply(
        text=None,
        tool_calls=[
            ToolCall(id="c1", name="finish", arguments='{"summary": "done"}'),
            ToolCall(id="c2", name="write_file", arguments='{"path": "late.txt", "content": "x"}'),
        ],
    )
    result = run("Finish early", cfg, chat_fn=FakeChat([reply]))
    assert result.status == "finished"
    assert not (ws / "late.txt").exists()


def test_finish_with_bad_arguments_does_not_stop(cfg: RunConfig) -> None:
    fake = FakeChat([act("c1", "finish"), act("c2", "finish", summary="ok now")])  # first has no summary
    result = run("Finish", cfg, chat_fn=fake)
    assert (result.status, result.steps, result.summary) == ("finished", 2, "ok now")


# ---------- trace ----------

def test_every_step_is_traced(cfg: RunConfig, tmp_path: Path) -> None:
    tracer = Tracer(tmp_path / "trace-here")
    fake = FakeChat([act("c1", "read_file", path="calc.py"), act("c2", "finish", summary="done")])
    run("Read it", cfg, chat_fn=fake, tracer=tracer)

    events = [json.loads(line)["event"] for line in tracer.path.read_text(encoding="utf-8").splitlines()]
    assert events == ["run_start", "llm_call", "tool_call", "llm_call", "tool_call", "run_end"]
    summary = tracer.summary()
    assert (summary["steps"], summary["tool_calls"], summary["errors"]) == (2, 2, 0)


def test_default_trace_goes_to_runs_dir_not_the_workspace(cfg: RunConfig, ws: Path) -> None:
    run("Hi", cfg, chat_fn=FakeChat([act("c1", "finish", summary="done")]))
    assert list(cfg.runs_dir.glob("*/trace.jsonl"))
    assert not list(ws.rglob("trace.jsonl"))
