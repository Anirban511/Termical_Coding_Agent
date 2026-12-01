"""Eval tasks: load them, copy one into a clean workspace (never the solution), and judge it with pytest."""

from __future__ import annotations

import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

TASKS_DIR = Path("evals/tasks")
NOT_FOR_AGENT = ("solution", "task.txt", "__pycache__", ".pytest_cache")
PYTEST_TIMEOUT = 60


@dataclass
class EvalTask:
    """One benchmark task folder: buggy src/, failing tests/, task.txt, and a hidden solution/."""

    name: str
    path: Path
    instruction: str


def load_tasks(root: Path = TASKS_DIR) -> list[EvalTask]:
    """Every task folder under root, sorted by name (01-, 02-, ...)."""
    return [
        EvalTask(name=p.name, path=p, instruction=(p / "task.txt").read_text(encoding="utf-8").strip())
        for p in sorted(root.iterdir())
        if (p / "task.txt").is_file()
    ]


def prepare_workspace(task: EvalTask, dest: Path) -> Path:
    """Copy the task to dest WITHOUT the solution, so the agent cannot read the answer."""
    shutil.copytree(task.path, dest, ignore=shutil.ignore_patterns(*NOT_FOR_AGENT))
    return dest


def apply_solution(task: EvalTask, dest: Path) -> None:
    """Overwrite dest with the solution files (used only to check that the task is fair)."""
    shutil.copytree(task.path / "solution", dest, dirs_exist_ok=True)


def run_pytest(workspace: Path) -> tuple[int, str]:
    """Run the task's tests OURSELVES; the exit code is the verdict (0 = pass, 1 = tests failed)."""
    command = [sys.executable, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider"]
    try:
        done = subprocess.run(
            command, cwd=workspace, capture_output=True, text=True, timeout=PYTEST_TIMEOUT
        )
    except subprocess.TimeoutExpired:
        return -1, f"pytest did not finish within {PYTEST_TIMEOUT}s"
    return done.returncode, done.stdout + done.stderr
