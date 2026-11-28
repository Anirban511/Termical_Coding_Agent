"""Tests for forge.tools. Every test gets its own empty workspace inside pytest's tmp_path."""

from pathlib import Path

import pytest

from forge.registry import REGISTRY, openai_schemas
from forge.tools import (
    MAX_GREP_HITS,
    Context,
    EditFileArgs,
    FinishArgs,
    GrepArgs,
    ListDirArgs,
    ReadFileArgs,
    RunTestsArgs,
    ToolError,
    WriteFileArgs,
    edit_file,
    finish,
    grep,
    list_dir,
    read_file,
    run_tests,
    safe_path,
    write_file,
)

ALL_TOOLS = ["read_file", "write_file", "edit_file", "list_dir", "grep", "run_tests", "finish"]


@pytest.fixture
def ws(tmp_path: Path) -> Path:
    """A workspace folder with a secret file NEXT to it (outside), to test escapes."""
    (tmp_path / "secret.txt").write_text("TOP SECRET", encoding="utf-8")
    workspace = tmp_path / "ws"
    workspace.mkdir()
    return workspace


@pytest.fixture
def ctx(ws: Path) -> Context:
    return Context(workspace=ws)


def write(ws: Path, rel: str, text: str) -> Path:
    path = ws / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="")
    return path


# ---------- registration ----------

def test_all_seven_tools_are_on_the_menu() -> None:
    for name in ALL_TOOLS:
        assert name in REGISTRY
    menu = [s["function"]["name"] for s in openai_schemas()]
    assert set(ALL_TOOLS) <= set(menu)


# ---------- safe_path: the workspace wall ----------

def test_safe_path_allows_paths_inside(ctx: Context) -> None:
    assert safe_path(ctx, "src/a.py") == ctx.workspace / "src" / "a.py"


@pytest.mark.parametrize("bad", ["../secret.txt", "src/../../secret.txt"])
def test_safe_path_blocks_escape(ctx: Context, bad: str) -> None:
    with pytest.raises(ToolError, match="outside the workspace"):
        safe_path(ctx, bad)


def test_safe_path_blocks_absolute_path(ctx: Context, ws: Path) -> None:
    with pytest.raises(ToolError, match="outside the workspace"):
        safe_path(ctx, str(ws.parent / "secret.txt"))


def test_read_file_cannot_read_secret_outside(ctx: Context) -> None:
    with pytest.raises(ToolError):
        read_file(ReadFileArgs(path="../secret.txt"), ctx)


# ---------- read_file ----------

def test_read_file_adds_line_numbers_and_ranges(ctx: Context, ws: Path) -> None:
    write(ws, "calc.py", "a\nb\nc\n")
    assert read_file(ReadFileArgs(path="calc.py"), ctx) == "1| a\n2| b\n3| c"
    assert read_file(ReadFileArgs(path="calc.py", start_line=2, end_line=3), ctx) == "2| b\n3| c"


def test_read_file_missing_file_is_an_error(ctx: Context) -> None:
    with pytest.raises(ToolError, match="does not exist"):
        read_file(ReadFileArgs(path="nope.py"), ctx)


# ---------- write_file ----------

def test_write_file_creates_folders(ctx: Context, ws: Path) -> None:
    out = write_file(WriteFileArgs(path="new/deep/x.py", content="x = 1\n"), ctx)
    assert (ws / "new" / "deep" / "x.py").read_text(encoding="utf-8") == "x = 1\n"
    assert "new/deep/x.py" in out


# ---------- edit_file ----------

def test_edit_file_replaces_exactly_once(ctx: Context, ws: Path) -> None:
    path = write(ws, "calc.py", "def add(a, b):\n    return a + b + 1\n")
    edit_file(EditFileArgs(path="calc.py", old_text="a + b + 1", new_text="a + b"), ctx)
    assert path.read_text(encoding="utf-8") == "def add(a, b):\n    return a + b\n"


def test_edit_file_zero_matches_is_an_error(ctx: Context, ws: Path) -> None:
    write(ws, "calc.py", "x = 1\n")
    with pytest.raises(ToolError, match="not found"):
        edit_file(EditFileArgs(path="calc.py", old_text="y = 2", new_text="y = 3"), ctx)


def test_edit_file_two_matches_is_an_error_and_file_unchanged(ctx: Context, ws: Path) -> None:
    path = write(ws, "calc.py", "x = 1\nx = 1\n")
    with pytest.raises(ToolError, match="appears 2 times"):
        edit_file(EditFileArgs(path="calc.py", old_text="x = 1", new_text="x = 2"), ctx)
    assert path.read_text(encoding="utf-8") == "x = 1\nx = 1\n"


# ---------- list_dir ----------

def test_list_dir_is_recursive_and_skips_junk(ctx: Context, ws: Path) -> None:
    write(ws, "src/calc.py", "")
    write(ws, "README.md", "")
    for junk in (".git/HEAD", "__pycache__/x.pyc", ".venv/lib.py"):
        write(ws, junk, "")
    assert list_dir(ListDirArgs(), ctx).splitlines() == ["README.md", "src/", "src/calc.py"]


# ---------- grep ----------

def test_grep_returns_path_and_line(ctx: Context, ws: Path) -> None:
    write(ws, "src/calc.py", "def add(a, b):\n    return a + b\n")
    write(ws, "src/other.py", "nothing here\n")
    assert grep(GrepArgs(pattern="def add"), ctx) == "src/calc.py:1: def add(a, b):"
    assert grep(GrepArgs(pattern="zzz"), ctx) == "No matches for 'zzz'."


def test_grep_stops_at_the_hit_limit(ctx: Context, ws: Path) -> None:
    write(ws, "big.txt", "hit\n" * (MAX_GREP_HITS + 20))
    lines = grep(GrepArgs(pattern="hit"), ctx).splitlines()
    assert len(lines) == MAX_GREP_HITS + 1
    assert "stopped at" in lines[-1]


# ---------- run_tests ----------

def test_run_tests_reports_pass_and_fail(ctx: Context, ws: Path) -> None:
    write(ws, "calc.py", "def add(a, b):\n    return a + b + 1\n")
    write(ws, "test_calc.py", "from calc import add\n\ndef test_add():\n    assert add(2, 3) == 5\n")
    failing = run_tests(RunTestsArgs(), ctx)
    assert failing.startswith("exit code 1")
    assert "1 failed" in failing

    write(ws, "calc.py", "def add(a, b):\n    return a + b\n")
    passing = run_tests(RunTestsArgs(path="test_calc.py"), ctx)
    assert passing.startswith("exit code 0")
    assert "1 passed" in passing


def test_run_tests_timeout_is_an_error(ws: Path) -> None:
    write(ws, "test_slow.py", "import time\n\ndef test_slow():\n    time.sleep(30)\n")
    with pytest.raises(ToolError, match="did not finish within 1 seconds"):
        run_tests(RunTestsArgs(), Context(workspace=ws, command_timeout=1))


# ---------- finish ----------

def test_finish_returns_the_summary(ctx: Context) -> None:
    assert finish(FinishArgs(summary="fixed add"), ctx) == "fixed add"
