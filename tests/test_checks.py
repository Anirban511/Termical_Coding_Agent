"""Tests for forge.checks: each rule has a case that passes and a case that warns, plus the loop wiring."""

import json
from pathlib import Path
from typing import Any

import pytest

from forge.checks import checks_line, compare, named_files, snapshot_workspace
from forge.llm import LLMReply, ToolCall
from forge.loop import RunConfig, run
from forge.trace import Tracer

TASK = "Invoice totals are one cent low. Fix to_cents."


def write(root: Path, files: dict[str, str]) -> None:
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")


@pytest.fixture
def ws(tmp_path: Path) -> Path:
    root = tmp_path / "ws"
    write(root, {
        "pytest.ini": "[pytest]\npythonpath = src\n",
        "requirements.txt": "pydantic>=2\n# a comment\n",
        "src/shop/__init__.py": "",
        "src/shop/money.py": "def to_cents(x):\n    return int(x * 100)\n",
        "src/shop/cart.py": "from shop.money import to_cents\n",
        "src/shop/invoice.py": "from shop.cart import to_cents\n",
        "src/mail/sender.py": "def send():\n    return 1\n",
        "tests/test_money.py": "from shop.money import to_cents\n\ndef test_a():\n    assert to_cents(1) == 100\n    assert to_cents(0) == 0\n\ndef test_b():\n    assert True\n",
    })
    return root


def warnings_after(ws: Path, changes: dict[str, str | None], task: str = TASK) -> list[str]:
    before = snapshot_workspace(ws)
    for rel, text in changes.items():
        if text is None:
            (ws / rel).unlink()
        else:
            write(ws, {rel: text})
    return compare(before, snapshot_workspace(ws), task)


def test_a_clean_fix_has_no_warnings(ws: Path) -> None:
    assert warnings_after(ws, {"src/shop/money.py": "def to_cents(x):\n    return round(x * 100)\n"}) == []


def test_removed_test_function_warns(ws: Path) -> None:
    text = "from shop.money import to_cents\n\ndef test_a():\n    assert to_cents(1) == 100\n    assert to_cents(0) == 0\n"
    assert warnings_after(ws, {"tests/test_money.py": text}) == [
        "test_b removed", "fewer asserts in tests/test_money.py (3 -> 2)",
    ]


def test_fewer_asserts_warns(ws: Path) -> None:
    text = "from shop.money import to_cents\n\ndef test_a():\n    assert to_cents(1) == 100\n\ndef test_b():\n    assert True\n"
    assert warnings_after(ws, {"tests/test_money.py": text}) == ["fewer asserts in tests/test_money.py (3 -> 2)"]


def test_deleted_test_file_warns(ws: Path) -> None:
    assert warnings_after(ws, {"tests/test_money.py": None}) == ["tests/test_money.py deleted"]


def test_adding_a_test_is_fine(ws: Path) -> None:
    assert warnings_after(ws, {"tests/test_extra.py": "def test_c():\n    assert 1\n"}) == []


def test_new_import_cycle_warns_but_an_old_one_does_not(ws: Path) -> None:
    cycle = {"src/a.py": "import b\n", "src/b.py": "import a\n"}
    assert warnings_after(ws, cycle, task="Fix a.py") == ["new import cycle: src/a.py <-> src/b.py"]
    assert warnings_after(ws, {"src/a.py": "import b\nX = 1\n"}, task="Fix a.py") == []


def test_new_dependency_warns(ws: Path) -> None:
    assert warnings_after(ws, {"requirements.txt": "pydantic>=2\nRequests==2.0\n"}) == ["new dependency: requests"]
    assert warnings_after(ws, {"requirements.txt": "pydantic>=2.5\n"}) == []


def test_new_dependency_in_pyproject_warns(ws: Path) -> None:
    write(ws, {"pyproject.toml": '[project]\nname = "x"\ndependencies = ["typer"]\n'})
    assert warnings_after(ws, {"pyproject.toml": '[project]\nname = "x"\ndependencies = ["typer", "numpy>=2"]\n'}) == [
        "new dependency: numpy"
    ]


def test_out_of_scope_file_warns(ws: Path) -> None:
    assert warnings_after(ws, {"src/mail/sender.py": "def send():\n    return 2\n"}) == ["out of scope: src/mail/sender.py"]


def test_scope_includes_what_named_files_use_and_who_uses_them(ws: Path) -> None:
    task = "The invoice total is wrong."
    assert warnings_after(ws, {"src/shop/money.py": "def to_cents(x):\n    return round(x * 100)\n"}, task) == []
    assert named_files(task, snapshot_workspace(ws)) == {"src/shop/invoice.py"}


def test_out_of_scope_is_skipped_when_the_task_names_no_file(ws: Path) -> None:
    assert warnings_after(ws, {"src/mail/sender.py": "X = 1\n"}, task="Totals are one cent low.") == []


def test_checks_line_format() -> None:
    assert checks_line([]) == ""
    assert checks_line(["test_b removed"]) == "CHECKS: 1 warning (test_b removed)"
    assert checks_line(list("abcd")) == "CHECKS: 4 warnings (a; b; c; +1 more)"


def act(name: str, **args: Any) -> LLMReply:
    return LLMReply(text=None, tool_calls=[ToolCall(id="c1", name=name, arguments=json.dumps(args))], tokens_in=10, tokens_out=1)


class Script:
    def __init__(self, *replies: LLMReply) -> None:
        self.replies = list(replies)
        self.seen: list[list[dict[str, Any]]] = []
        self.tools: list[str] = []

    def __call__(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> LLMReply:
        self.seen.append([dict(m) for m in messages])
        self.tools = [t["function"]["name"] for t in tools]
        return self.replies.pop(0)


def test_loop_appends_checks_line_after_the_gate(ws: Path, tmp_path: Path) -> None:
    model = Script(act("write_file", path="tests/test_money.py", content="def test_a():\n    assert True\n"),
                   act("finish", summary="done"))
    run(TASK, RunConfig(workspace=ws, runs_dir=tmp_path / "runs"), chat_fn=model, tracer=Tracer(tmp_path / "t"))
    tool_msg = model.seen[1][-1]["content"]
    gate_at, checks_at = tool_msg.index("GATE:"), tool_msg.index("CHECKS:")
    assert gate_at < checks_at and "test_b removed" in tool_msg and "fewer asserts" in tool_msg
    events = [json.loads(x) for x in (tmp_path / "t" / "trace.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [e["warnings"] for e in events if e["event"] == "checks"] == [
        ["test_b removed", "fewer asserts in tests/test_money.py (3 -> 1)"]
    ]
    assert {"find_dependents", "related_tests"} <= set(model.tools)


def test_no_map_hides_repo_tools_and_skips_checks(ws: Path, tmp_path: Path) -> None:
    model = Script(act("write_file", path="tests/test_money.py", content="def test_a():\n    assert True\n"),
                   act("finish", summary="done"))
    cfg = RunConfig(workspace=ws, runs_dir=tmp_path / "runs", repo_map=False)
    run(TASK, cfg, chat_fn=model, tracer=Tracer(tmp_path / "t"))
    assert "CHECKS:" not in model.seen[1][-1]["content"]
    assert "find_dependents" not in model.tools and "edit_file" in model.tools
