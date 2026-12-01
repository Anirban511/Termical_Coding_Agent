"""Change checks: fixed rules that compare the workspace with a snapshot taken when the run started.

Tests passing is not enough: a change can pass by deleting a test, adding an import cycle,
pulling in a new package, or touching files that have nothing to do with the task.
"""

from __future__ import annotations

import ast
import hashlib
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

from forge.repomap import RepoMap, build_map, is_test
from forge.tools import _walk_files

MAX_SHOWN = 3
_SPLIT_NAME = re.compile(r"[<>=!~;\[ @(]")
_WORD = re.compile(r"[A-Za-z_][\w./]*")


@dataclass
class TestInfo:
    names: set[str]
    asserts: int


@dataclass
class Snapshot:
    """What the workspace looked like at one moment, reduced to what the rules compare."""

    hashes: dict[str, str]
    tests: dict[str, TestInfo | None]
    defs: dict[str, set[str]]
    deps: set[str]
    repo: RepoMap


def take_snapshot(root: Path, files: list[Path]) -> Snapshot:
    root = Path(root).resolve()
    rel = {p.resolve().relative_to(root).as_posix(): p for p in files}
    hashes = {r: hashlib.sha256(p.read_bytes()).hexdigest() for r, p in rel.items()}
    trees = {r: _parse(p) for r, p in rel.items() if r.endswith(".py")}
    tests = {r: _test_info(t) for r, t in trees.items() if is_test(r) and not r.endswith("conftest.py")}
    defs = {r: _top_level_names(t) for r, t in trees.items() if t is not None}
    return Snapshot(hashes, tests, defs, _dependencies(root), build_map(root, files))


def snapshot_workspace(root: Path) -> Snapshot:
    """Snapshot every file the tools can see (same skipped folders as list_dir and grep)."""
    return take_snapshot(root, list(_walk_files(Path(root).resolve())))


def compare(before: Snapshot, after: Snapshot, task: str) -> list[str]:
    """Every rule, in order. An empty list means all checks passed."""
    return [
        *_tests_removed(before, after),
        *(f"new import cycle: {' <-> '.join(c)}" for c in after.repo.cycles() if c not in before.repo.cycles()),
        *(f"new dependency: {d}" for d in sorted(after.deps - before.deps)),
        *_out_of_scope(before, after, task),
    ]


def checks_line(warnings: list[str]) -> str:
    """One line for the model, or '' when there is nothing to say."""
    if not warnings:
        return ""
    more = f"; +{len(warnings) - MAX_SHOWN} more" if len(warnings) > MAX_SHOWN else ""
    noun = "warning" if len(warnings) == 1 else "warnings"
    return f"CHECKS: {len(warnings)} {noun} ({'; '.join(warnings[:MAX_SHOWN])}{more})"


def _tests_removed(before: Snapshot, after: Snapshot) -> list[str]:
    found = []
    for path, was in before.tests.items():
        now = after.tests.get(path)
        if path not in after.hashes:
            found.append(f"{path} deleted")
        elif was is None:
            continue
        elif now is None:
            found.append(f"{path} no longer parses")
        else:
            found += [f"{name} removed" for name in sorted(was.names - now.names)]
            if now.asserts < was.asserts:
                found.append(f"fewer asserts in {path} ({was.asserts} -> {now.asserts})")
    return found


def _out_of_scope(before: Snapshot, after: Snapshot, task: str) -> list[str]:
    """Changed files not connected to any file the task names. Skipped when the task names none."""
    named = named_files(task, before)
    if not named:
        return []
    connected = set(named)
    for path in named:
        connected |= set(before.repo.dependents(path)) | _uses(before.repo, path)
    changed = {p for p in before.hashes.keys() | after.hashes.keys() if before.hashes.get(p) != after.hashes.get(p)}
    return [f"out of scope: {p}" for p in sorted(changed - connected) if p.endswith(".py") and not is_test(p)]


def named_files(task: str, snap: Snapshot) -> set[str]:
    """Files the task mentions by path, file name, module name, or a function/class defined in them."""
    words = {w.rstrip(".") for w in _WORD.findall(task)}
    found = set()
    for path, names in snap.defs.items():
        if is_test(path):
            continue
        module = path.removeprefix("src/").removesuffix(".py").replace("/", ".")
        stem = module.rsplit(".", 1)[-1]
        keys = {path, path.rsplit("/", 1)[-1], module} | ({stem} if stem != "__init__" else set()) | names
        if keys & words:
            found.add(path)
    return found


def _uses(repo: RepoMap, path: str) -> set[str]:
    """Files `path` imports, directly or not: the bug behind a named file can live there."""
    seen: set[str] = set()
    todo = [path]
    while todo:
        for nxt in repo.imports.get(todo.pop(), ()):
            if nxt not in seen:
                seen.add(nxt)
                todo.append(nxt)
    return seen


def _parse(path: Path) -> ast.Module | None:
    try:
        return ast.parse(path.read_text(encoding="utf-8"))
    except (SyntaxError, UnicodeDecodeError, ValueError):
        return None


def _test_info(tree: ast.Module | None) -> TestInfo | None:
    if tree is None:
        return None
    nodes = list(ast.walk(tree))
    names = {n.name for n in nodes if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("test")}
    return TestInfo(names, sum(isinstance(n, ast.Assert) for n in nodes))


def _top_level_names(tree: ast.Module) -> set[str]:
    return {n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}


def _dependencies(root: Path) -> set[str]:
    """Package names from requirements*.txt and pyproject.toml, lower-cased without versions."""
    lines: list[str] = []
    for req in sorted(root.glob("requirements*.txt")):
        lines += req.read_text(encoding="utf-8", errors="replace").splitlines()
    pyproject = root / "pyproject.toml"
    if pyproject.is_file():
        try:
            project = tomllib.loads(pyproject.read_text(encoding="utf-8")).get("project", {})
        except tomllib.TOMLDecodeError:
            project = {}
        lines += project.get("dependencies", [])
        for extra in project.get("optional-dependencies", {}).values():
            lines += extra
    names = {_SPLIT_NAME.split(line.strip(), 1)[0].lower() for line in lines}
    return {n for n in names if n and not n.startswith(("#", "-"))}
