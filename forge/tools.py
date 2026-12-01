"""The 9 tools the model can call: read, write, edit, list, grep, run tests, two repo-map tools, finish.

Why this module exists: the model can only produce text. These functions are its hands.
Each one is registered with @tool, so the model sees it on the menu and the dispatcher
(T4) can run it by name.

Error rule: when the MODEL makes a mistake (wrong path, text not found, path outside the
workspace) a tool raises ToolError with a message that tells the model how to fix it.
The dispatcher turns that into text the model reads. Any other exception is our bug.
"""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, Field

from forge.registry import tool
from forge.repomap import RepoMap, build_map

SKIP_DIRS = {".git", "__pycache__", ".venv", "node_modules", ".pytest_cache"}
MAX_LIST_ENTRIES = 200
MAX_GREP_HITS = 50


class ToolError(Exception):
    """A mistake the model made. The message is shown to the model so it can correct itself."""


@dataclass
class Context:
    """What every tool needs to know about the current run: where it may work, and time limits."""

    workspace: Path
    command_timeout: int = 30  # seconds before a command (like pytest) is killed

    def __post_init__(self) -> None:
        # Resolve once ("." -> full absolute path) so every safety check compares real paths.
        self.workspace = Path(self.workspace).resolve()


def safe_path(ctx: Context, p: str) -> Path:
    """Turn a path from the model into a real path, and refuse anything outside the workspace.

    Why: the model must never read or write files outside the folder it was given
    (`../secret.txt`, `C:/Windows/...`, `/etc/passwd`). `resolve()` removes `..` and follows
    links first, so tricks like `a/../../x` are caught too.
    """
    full = (ctx.workspace / p).resolve()  # an absolute `p` replaces the workspace, then gets caught below
    if not full.is_relative_to(ctx.workspace):
        raise ToolError(f"Path '{p}' is outside the workspace. Use a path inside it, like 'src/app.py'.")
    return full


def _rel(ctx: Context, path: Path) -> str:
    """Show paths to the model relative to the workspace, with / on every OS."""
    rel = path.relative_to(ctx.workspace).as_posix()
    return rel if rel != "." else "."


def _walk_files(root: Path) -> Iterator[Path]:
    """Yield every file under `root` in sorted order, skipping folders like .git and .venv."""
    if root.is_file():
        yield root
        return
    for dirpath, dirnames, filenames in os.walk(root):
        # Editing `dirnames` in place tells os.walk not to go into those folders at all.
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for name in sorted(filenames):
            yield Path(dirpath) / name


# ---------------------------------------------------------------- read_file

class ReadFileArgs(BaseModel):
    path: str = Field(description="File path relative to the workspace, e.g. 'src/calc.py'")
    start_line: int | None = Field(default=None, ge=1, description="First line to show (1-based)")
    end_line: int | None = Field(default=None, ge=1, description="Last line to show (inclusive)")


@tool(
    "read_file",
    "Read a text file and return it with line numbers. Use this before editing a file. "
    "For big files, pass start_line/end_line. Do not use it on folders (use list_dir).",
    ReadFileArgs,
)
def read_file(args: ReadFileArgs, ctx: Context) -> str:
    path = safe_path(ctx, args.path)
    if not path.is_file():
        raise ToolError(f"File '{args.path}' does not exist. Use list_dir to see what files exist.")
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    if not lines:
        return f"(file '{args.path}' is empty)"
    start = args.start_line or 1
    end = min(args.end_line or len(lines), len(lines))
    if start > end:
        raise ToolError(f"start_line {start} is after end_line {end}; the file has {len(lines)} lines.")
    width = len(str(end))
    return "\n".join(f"{n:>{width}}| {lines[n - 1]}" for n in range(start, end + 1))


# ---------------------------------------------------------------- write_file

class WriteFileArgs(BaseModel):
    path: str = Field(description="File path relative to the workspace")
    content: str = Field(description="The full new content of the file")


@tool(
    "write_file",
    "Create a new file, or replace a whole file, with the given content. Creates folders as "
    "needed. To change part of an existing file, use edit_file instead.",
    WriteFileArgs,
)
def write_file(args: WriteFileArgs, ctx: Context) -> str:
    path = safe_path(ctx, args.path)
    if path.is_dir():
        raise ToolError(f"'{args.path}' is a folder, not a file.")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(args.content, encoding="utf-8", newline="")  # newline="": write exactly what we got
    return f"Wrote {len(args.content)} characters to {_rel(ctx, path)}"


# ---------------------------------------------------------------- edit_file

class EditFileArgs(BaseModel):
    path: str = Field(description="File path relative to the workspace")
    old_text: str = Field(min_length=1, description="Exact text to replace; must appear exactly once")
    new_text: str = Field(description="Text to put in its place (may be empty to delete)")


@tool(
    "edit_file",
    "Replace one exact piece of text in a file. old_text must match the file exactly "
    "(spaces and indentation included) and appear exactly once; include nearby lines to make "
    "it unique. Read the file first. Do not use it to create files (use write_file).",
    EditFileArgs,
)
def edit_file(args: EditFileArgs, ctx: Context) -> str:
    path = safe_path(ctx, args.path)
    if not path.is_file():
        raise ToolError(f"File '{args.path}' does not exist. Use write_file to create it.")
    text = path.read_text(encoding="utf-8")
    count = text.count(args.old_text)
    if count == 0:
        raise ToolError(
            f"old_text was not found in '{args.path}'. Read the file again and copy the text exactly."
        )
    if count > 1:
        raise ToolError(
            f"old_text appears {count} times in '{args.path}'. Include more surrounding lines "
            "so it matches exactly once."
        )
    path.write_text(text.replace(args.old_text, args.new_text, 1), encoding="utf-8", newline="")
    return f"Edited {_rel(ctx, path)}: replaced 1 occurrence."


# ---------------------------------------------------------------- list_dir

class ListDirArgs(BaseModel):
    path: str = Field(default=".", description="Folder relative to the workspace; '.' is the top")


@tool(
    "list_dir",
    "List files and folders (recursively) under a folder, as paths relative to the workspace. "
    "Folders end with '/'. Skips .git, .venv and caches. Use it to find files before reading them.",
    ListDirArgs,
)
def list_dir(args: ListDirArgs, ctx: Context) -> str:
    root = safe_path(ctx, args.path)
    if not root.is_dir():
        raise ToolError(f"'{args.path}' is not a folder.")
    entries: list[str] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        here = Path(dirpath)
        entries += [_rel(ctx, here / d) + "/" for d in dirnames]
        entries += [_rel(ctx, here / f) for f in sorted(filenames)]
        if len(entries) > MAX_LIST_ENTRIES:  # collected more than we show: stop walking
            break
    if not entries:
        return f"(folder '{args.path}' is empty)"
    shown = sorted(entries)[:MAX_LIST_ENTRIES]
    if len(entries) > MAX_LIST_ENTRIES:
        shown.append(f"[stopped at {MAX_LIST_ENTRIES} entries; list a smaller folder]")
    return "\n".join(shown)


# ---------------------------------------------------------------- grep

class GrepArgs(BaseModel):
    pattern: str = Field(min_length=1, description="Plain text to search for (case-sensitive, not a regex)")
    path: str = Field(default=".", description="File or folder to search, relative to the workspace")


@tool(
    "grep",
    "Search files for a plain piece of text and return matching lines as 'path:line: text'. "
    f"Use it to find where a name is defined or used. At most {MAX_GREP_HITS} matches.",
    GrepArgs,
)
def grep(args: GrepArgs, ctx: Context) -> str:
    root = safe_path(ctx, args.path)
    if not root.exists():
        raise ToolError(f"'{args.path}' does not exist.")
    hits: list[str] = []
    for file in _walk_files(root):
        try:
            lines = file.read_text(encoding="utf-8").splitlines()
        except (UnicodeDecodeError, OSError):
            continue  # binary or unreadable file: not useful to the model
        for n, line in enumerate(lines, start=1):
            if args.pattern in line:
                hits.append(f"{_rel(ctx, file)}:{n}: {line.strip()}")
                if len(hits) == MAX_GREP_HITS:
                    hits.append(f"[stopped at {MAX_GREP_HITS} matches; search a smaller folder]")
                    return "\n".join(hits)
    return "\n".join(hits) if hits else f"No matches for '{args.pattern}'."


# ---------------------------------------------------------------- run_tests

class RunTestsArgs(BaseModel):
    path: str | None = Field(
        default=None, description="Test file or folder to run; leave empty to run all tests"
    )


@tool(
    "run_tests",
    "Run pytest in the workspace (quiet, stops at the first failure) and return the exit code "
    "and output. Use it to check whether your change fixed the problem.",
    RunTestsArgs,
)
def run_tests(args: RunTestsArgs, ctx: Context) -> str:
    # A list of words, never one shell string: no shell=True, so nothing can be injected.
    command = [sys.executable, "-B", "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider"]
    if args.path:
        command.append(str(safe_path(ctx, args.path)))
    try:
        done = subprocess.run(
            command,
            cwd=ctx.workspace,
            capture_output=True,
            text=True,
            timeout=ctx.command_timeout,
        )
    except subprocess.TimeoutExpired:
        raise ToolError(
            f"Tests did not finish within {ctx.command_timeout} seconds and were stopped. "
            "Look for an infinite loop."
        ) from None
    return f"exit code {done.returncode}\n{done.stdout}{done.stderr}".rstrip()


# ---------------------------------------------------------------- repo map

class RepoPathArgs(BaseModel):
    path: str = Field(description="A .py file relative to the workspace, e.g. 'src/shop/money.py'")


def _map_for(args: RepoPathArgs, ctx: Context) -> tuple[RepoMap, str]:
    target = safe_path(ctx, args.path)
    if target.suffix != ".py" or not target.is_file():
        raise ToolError(f"{args.path} is not a .py file in the workspace. Use list_dir to find the right path.")
    return build_map(ctx.workspace, _walk_files(ctx.workspace)), _rel(ctx, target)


def _listing(title: str, files: list[str], repo: RepoMap) -> str:
    lines = [title, *(f"- {f}" for f in files)] if files else [title.replace(":", ": none")]
    if repo.skipped:
        lines.append(f"(not parsed, syntax error: {', '.join(repo.skipped)})")
    return "\n".join(lines)


@tool(
    "find_dependents",
    "List every Python file that imports the given file, directly or through other files. "
    "Use it BEFORE changing a function or constant that other files might rely on. Python imports only.",
    RepoPathArgs,
)
def find_dependents(args: RepoPathArgs, ctx: Context) -> str:
    repo, rel = _map_for(args, ctx)
    return _listing(f"Files that depend on {rel}:", repo.dependents(rel), repo)


@tool(
    "related_tests",
    "List the test files that exercise the given file, directly or through other files. "
    "Use it to know which tests can break when you change that file.",
    RepoPathArgs,
)
def related_tests(args: RepoPathArgs, ctx: Context) -> str:
    repo, rel = _map_for(args, ctx)
    return _listing(f"Tests related to {rel}:", repo.related_tests(rel), repo)


# ---------------------------------------------------------------- finish

class FinishArgs(BaseModel):
    summary: str = Field(description="One or two sentences: what you changed and how you checked it")


@tool(
    "finish",
    "Call this exactly once when the task is done (or cannot be done), with a short summary. "
    "The run stops after this call.",
    FinishArgs,
)
def finish(args: FinishArgs, ctx: Context) -> str:
    return args.summary
