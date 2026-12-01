"""Repo map: which workspace file imports which, built with ast, so a fix can follow the chain."""

from __future__ import annotations

import ast
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

@dataclass
class RepoMap:
    """Import graph of one workspace. Keys and values are paths like 'src/shop/cart.py'."""

    imports: dict[str, set[str]]
    top_level: dict[str, set[str]] = field(default_factory=dict)
    skipped: list[str] = field(default_factory=list)

    def dependents(self, path: str) -> list[str]:
        """Files that import `path`, directly or through other files."""
        importers: dict[str, set[str]] = {}
        for src, targets in self.imports.items():
            for target in targets:
                importers.setdefault(target, set()).add(src)
        seen: set[str] = set()
        todo = [path]
        while todo:
            for src in importers.get(todo.pop(), ()):
                if src not in seen and src != path:
                    seen.add(src)
                    todo.append(src)
        return sorted(seen)

    def related_tests(self, path: str) -> list[str]:
        """Test files that exercise `path`: it is a test itself, or a test imports it directly or not."""
        return sorted(f for f in {path, *self.dependents(path)} if is_test(f))

    def cycles(self) -> list[list[str]]:
        """Groups of files that import each other at import time (Tarjan's strongly connected components)."""
        index: dict[str, int] = {}
        low: dict[str, int] = {}
        stack: list[str] = []
        on_stack: set[str] = set()
        found: list[list[str]] = []

        def visit(node: str) -> None:
            index[node] = low[node] = len(index)
            stack.append(node)
            on_stack.add(node)
            for nxt in sorted(self.top_level.get(node, ())):
                if nxt not in index:
                    visit(nxt)
                    low[node] = min(low[node], low[nxt])
                elif nxt in on_stack:
                    low[node] = min(low[node], index[nxt])
            if low[node] == index[node]:
                group = []
                while True:
                    top = stack.pop()
                    on_stack.discard(top)
                    group.append(top)
                    if top == node:
                        break
                if len(group) > 1 or node in self.top_level.get(node, ()):
                    found.append(sorted(group))

        for node in sorted(self.top_level):
            if node not in index:
                visit(node)
        return sorted(found)


def is_test(path: str) -> bool:
    name = path.rsplit("/", 1)[-1]
    return name.startswith("test_") or name.endswith("_test.py") or name == "conftest.py"


def build_map(root: Path, files: Iterable[Path]) -> RepoMap:
    """Parse every .py file once; files with bad syntax are listed in `skipped`, not fatal."""
    root = Path(root).resolve()
    known = {p.resolve().relative_to(root).as_posix() for p in files if p.suffix == ".py"}
    imports: dict[str, set[str]] = {}
    top_level: dict[str, set[str]] = {}
    skipped: list[str] = []
    for rel in sorted(known):
        try:
            tree = ast.parse((root / rel).read_text(encoding="utf-8"), filename=rel)
        except (SyntaxError, UnicodeDecodeError, ValueError):
            skipped.append(rel)
            continue
        everywhere, at_import = _imports_of(rel, tree, known)
        imports[rel] = everywhere
        top_level[rel] = at_import
    return RepoMap(imports=imports, top_level=top_level, skipped=skipped)


def _imports_of(rel: str, tree: ast.Module, known: set[str]) -> tuple[set[str], set[str]]:
    everywhere: set[str] = set()
    at_import: set[str] = set()

    def walk(node: ast.AST, in_function: bool) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.If) and _is_type_checking(child.test):
                for other in child.orelse:
                    walk_one(other, in_function)
                continue
            walk_one(child, in_function)

    def walk_one(child: ast.AST, in_function: bool) -> None:
        if isinstance(child, (ast.Import, ast.ImportFrom)):
            found = _resolve(rel, child, known) - {rel}
            everywhere.update(found)
            if not in_function:
                at_import.update(found)
        elif (name := _literal_import(child)) and (f := _module_file(name.split("."), known, rel.split("/")[:-1])):
            everywhere.add(f)
        nested = in_function or isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda))
        walk(child, nested)

    walk(tree, False)
    return everywhere, at_import


def _literal_import(node: ast.AST) -> str | None:
    """'app.models' from importlib.import_module("app.models") or __import__("app.models"); None otherwise."""
    if not isinstance(node, ast.Call) or not node.args:
        return None
    func = node.func
    name = func.attr if isinstance(func, ast.Attribute) else func.id if isinstance(func, ast.Name) else ""
    arg = node.args[0]
    if name in ("import_module", "__import__") and isinstance(arg, ast.Constant) and isinstance(arg.value, str):
        return arg.value
    return None


def _is_type_checking(test: ast.expr) -> bool:
    return (isinstance(test, ast.Name) and test.id == "TYPE_CHECKING") or (
        isinstance(test, ast.Attribute) and test.attr == "TYPE_CHECKING"
    )


def _resolve(rel: str, node: ast.Import | ast.ImportFrom, known: set[str]) -> set[str]:
    """Turn one import statement into the workspace files it loads; outside modules (os, pytest) vanish."""
    folder = rel.split("/")[:-1]
    if isinstance(node, ast.Import):
        targets = [alias.name.split(".") for alias in node.names]
        return {f for t in targets if (f := _module_file(t, known, folder))}
    if node.level:
        base = folder[: len(folder) - (node.level - 1)]
        parts = [*base, *(node.module.split(".") if node.module else [])]
        roots: list[list[str]] = [[]]
    else:
        parts = node.module.split(".") if node.module else []
        roots = _roots(folder)
    found: set[str] = set()
    for alias in node.names:
        f = _module_file([*parts, alias.name], known, folder, roots) or _module_file(parts, known, folder, roots)
        if f:
            found.add(f)
    return found


def _roots(folder: list[str]) -> list[list[str]]:
    """Where an absolute import is looked up: the workspace top, src/, and the importing file's own folder."""
    return [[], ["src"], folder]


def _module_file(parts: list[str], known: set[str], folder: list[str], roots: list[list[str]] | None = None) -> str | None:
    if not parts:
        return None
    for root in roots if roots is not None else _roots(folder):
        stem = "/".join([*root, *parts])
        for candidate in (f"{stem}.py", f"{stem}/__init__.py"):
            if candidate in known:
                return candidate
    return None
