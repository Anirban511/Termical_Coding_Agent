"""Check every eval task is fair: tests FAIL on the buggy code and PASS with the solution.

Run from the project root:  uv run python scripts/check_eval_tasks.py
"""

import sys
import tempfile
from pathlib import Path

from forge.evals import apply_solution, load_tasks, prepare_workspace, run_pytest


def check(task_name: str, before: int, after: int, solution_files: list[Path]) -> list[str]:
    problems = []
    if before != 1:
        problems.append(f"before fix: pytest exit {before}, expected 1 (tests failed)")
    if after != 0:
        problems.append(f"with solution: pytest exit {after}, expected 0")
    if not solution_files:
        problems.append("solution/ is empty")
    if any(f.parts[0] != "src" for f in solution_files):
        problems.append("solution may only change files under src/, never the tests")
    return problems


def main() -> int:
    tasks = load_tasks()
    bad = 0
    for task in tasks:
        solution_files = [p.relative_to(task.path / "solution") for p in (task.path / "solution").rglob("*.py")]
        with tempfile.TemporaryDirectory() as tmp:
            ws = prepare_workspace(task, Path(tmp) / "ws")
            before, _ = run_pytest(ws)
            apply_solution(task, ws)
            after, output = run_pytest(ws)
        problems = check(task.name, before, after, solution_files)
        files = len(list((task.path / "src").rglob("*.py")))
        status = "ok " if not problems else "BAD"
        print(f"{status} {task.name:<22} src files={files}  before={before} after={after}")
        for p in problems:
            print(f"      - {p}")
        if problems and after != 0:
            print("      " + output.strip().splitlines()[-1])
        bad += bool(problems)
    print(f"\n{len(tasks) - bad}/{len(tasks)} tasks are fair")
    return 1 if bad or len(tasks) != 20 else 0


if __name__ == "__main__":
    sys.exit(main())
