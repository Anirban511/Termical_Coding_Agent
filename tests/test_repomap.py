"""Tests for forge.repomap and the find_dependents / related_tests tools."""

from pathlib import Path

import pytest

from forge.evals import apply_solution, load_tasks, prepare_workspace
from forge.repomap import RepoMap, build_map
from forge.tools import Context, RepoPathArgs, ToolError, find_dependents, related_tests

TASKS = Path(__file__).resolve().parent.parent / "evals" / "tasks"


def write(root: Path, files: dict[str, str]) -> Path:
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")
    return root


def mapped(root: Path) -> RepoMap:
    return build_map(root, root.rglob("*.py"))


@pytest.fixture
def shop(tmp_path: Path) -> Path:
    return write(tmp_path / "shop", {
        "src/app/__init__.py": "",
        "src/app/money.py": "import os\n\ndef to_cents(x):\n    return round(x * 100)\n",
        "src/app/cart.py": "from app.money import to_cents\n",
        "src/app/invoice.py": "from . import cart\nimport json\n",
        "src/app/broken.py": "def oops(:\n",
        "tests/test_invoice.py": "from app.invoice import cart\n",
        "tests/test_money.py": "from app import money\n",
    })


def test_imports_resolve_absolute_relative_and_package_imports(shop: Path) -> None:
    repo = mapped(shop)
    assert repo.imports["src/app/cart.py"] == {"src/app/money.py"}
    assert repo.imports["src/app/invoice.py"] == {"src/app/cart.py"}
    assert repo.imports["tests/test_money.py"] == {"src/app/money.py"}
    assert repo.imports["src/app/money.py"] == set()


def test_dependents_are_direct_and_indirect(shop: Path) -> None:
    assert mapped(shop).dependents("src/app/money.py") == [
        "src/app/cart.py", "src/app/invoice.py", "tests/test_invoice.py", "tests/test_money.py",
    ]
    assert mapped(shop).dependents("tests/test_invoice.py") == []


def test_related_tests_follow_the_chain(shop: Path) -> None:
    repo = mapped(shop)
    assert repo.related_tests("src/app/money.py") == ["tests/test_invoice.py", "tests/test_money.py"]
    assert repo.related_tests("src/app/invoice.py") == ["tests/test_invoice.py"]
    assert repo.related_tests("tests/test_money.py") == ["tests/test_money.py"]


def test_syntax_error_skips_only_that_file(shop: Path) -> None:
    repo = mapped(shop)
    assert repo.skipped == ["src/app/broken.py"] and "src/app/broken.py" not in repo.imports
    assert repo.cycles() == []


def test_cycle_found_but_type_checking_and_function_imports_are_not_cycles(tmp_path: Path) -> None:
    root = write(tmp_path / "r", {
        "a.py": "import b\n",
        "b.py": "import a\n",
        "c.py": "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    import d\n",
        "d.py": "import c\n",
        "e.py": "def later():\n    import f\n",
        "f.py": "import e\n",
    })
    repo = mapped(root)
    assert repo.cycles() == [["a.py", "b.py"]]
    assert "d.py" not in repo.imports["c.py"]
    assert repo.dependents("e.py") == ["f.py"] and "f.py" in repo.imports["e.py"]


def test_import_module_with_a_fixed_name_is_seen_but_computed_names_are_not(tmp_path: Path) -> None:
    root = write(tmp_path / "r", {
        "m.py": "",
        "n.py": "",
        "test_x.py": "import importlib\n\ndef test_a():\n    importlib.import_module('m')\n    __import__('n' + '')\n",
    })
    assert mapped(root).imports["test_x.py"] == {"m.py"}
    assert mapped(root).cycles() == []


def test_real_task_15_money_bug_reaches_the_invoice_test(tmp_path: Path) -> None:
    [task] = [t for t in load_tasks(TASKS) if t.name.startswith("15-")]
    repo = mapped(prepare_workspace(task, tmp_path / "ws"))
    money = next(f for f in repo.imports if f.endswith("money.py"))
    assert any("invoice" in t for t in repo.related_tests(money))


def test_real_task_17_cycle_is_found_and_the_fix_removes_it(tmp_path: Path) -> None:
    [task] = [t for t in load_tasks(TASKS) if t.name.startswith("17-")]
    ws = prepare_workspace(task, tmp_path / "ws")
    assert len(mapped(ws).cycles()) == 1
    apply_solution(task, ws)
    assert mapped(ws).cycles() == []


def test_tools_return_readable_lists(shop: Path) -> None:
    ctx = Context(workspace=shop)
    out = find_dependents(RepoPathArgs(path="src/app/cart.py"), ctx)
    assert out.splitlines()[:3] == ["Files that depend on src/app/cart.py:", "- src/app/invoice.py", "- tests/test_invoice.py"]
    assert "syntax error: src/app/broken.py" in out
    assert "none" in related_tests(RepoPathArgs(path="src/app/broken.py"), ctx)


@pytest.mark.parametrize("path", ["missing.py", "src/app", "../outside.py"])
def test_tools_reject_bad_paths(shop: Path, path: str) -> None:
    with pytest.raises(ToolError):
        find_dependents(RepoPathArgs(path=path), Context(workspace=shop))
