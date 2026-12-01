"""Tests for forge.evals and the shape of the 20 task folders."""

from pathlib import Path

import pytest

from forge.evals import EvalTask, apply_solution, load_tasks, prepare_workspace, run_pytest

REPO_TASKS = Path(__file__).resolve().parent.parent / "evals" / "tasks"


@pytest.fixture
def fake_task(tmp_path: Path) -> EvalTask:
    root = tmp_path / "tasks" / "01-fake"
    (root / "src").mkdir(parents=True)
    (root / "tests").mkdir()
    (root / "solution" / "src").mkdir(parents=True)
    (root / "task.txt").write_text("Fix sign.\n", encoding="utf-8")
    (root / "pytest.ini").write_text("[pytest]\npythonpath = src\n", encoding="utf-8")
    (root / "src" / "m.py").write_text("def f(x):\n    return x + 1\n", encoding="utf-8")
    (root / "solution" / "src" / "m.py").write_text("def f(x):\n    return x - 1\n", encoding="utf-8")
    (root / "tests" / "test_m.py").write_text("from m import f\n\ndef test_f():\n    assert f(3) == 2\n", encoding="utf-8")
    return load_tasks(tmp_path / "tasks")[0]


def test_load_tasks_reads_the_instruction(fake_task: EvalTask) -> None:
    assert (fake_task.name, fake_task.instruction) == ("01-fake", "Fix sign.")


def test_workspace_never_contains_the_answer(fake_task: EvalTask, tmp_path: Path) -> None:
    ws = prepare_workspace(fake_task, tmp_path / "ws")
    assert (ws / "src" / "m.py").exists() and (ws / "tests" / "test_m.py").exists()
    assert not (ws / "solution").exists() and not (ws / "task.txt").exists()


def test_fail_then_pass_even_when_the_fix_keeps_the_file_size(fake_task: EvalTask, tmp_path: Path) -> None:
    ws = prepare_workspace(fake_task, tmp_path / "ws")
    assert run_pytest(ws)[0] == 1
    apply_solution(fake_task, ws)
    code, output = run_pytest(ws)
    assert code == 0, output


def test_the_repo_has_20_well_formed_tasks() -> None:
    tasks = load_tasks(REPO_TASKS)
    assert len(tasks) == 20
    multi_file = 0
    for task in tasks:
        assert task.instruction, task.name
        assert (task.path / "pytest.ini").is_file(), task.name
        assert list((task.path / "tests").glob("test_*.py")), task.name
        solution = [p.relative_to(task.path / "solution") for p in (task.path / "solution").rglob("*.py")]
        assert solution and all(p.parts[0] == "src" for p in solution), task.name
        assert all((task.path / p).is_file() for p in solution), f"{task.name}: solution must replace a real file"
        multi_file += len(list((task.path / "src").rglob("*.py"))) > 1
    assert multi_file >= 5
