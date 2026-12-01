"""Eval tasks and the eval runner: copy a task (never the solution), run the agent, judge with the original tests."""

from __future__ import annotations

import csv
import shutil
import subprocess
import sys
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable

if TYPE_CHECKING:
    from forge.loop import ChatFn

TASKS_DIR = Path("evals/tasks")
NOT_FOR_AGENT = ("solution", "task.txt", "__pycache__", ".pytest_cache")
PYTEST_TIMEOUT = 60
RESULTS_DIR = Path("results")
SETTINGS: dict[str, dict[str, Any]] = {
    "gates": {"gates": True, "mode": "react", "repo_map": False},
    "no-gates": {"gates": False, "mode": "react", "repo_map": False},
    "plan": {"gates": True, "mode": "plan", "repo_map": False},
    "gates+map": {"gates": True, "mode": "react", "repo_map": True},
}
FIELDS = [
    "task", "setting", "run", "multi_file", "passed", "status", "steps",
    "tokens_in", "tokens_out", "seconds", "tool_calls", "errors", "tests_changed",
]
INFRA_ERRORS = (
    "RateLimitError", "APIConnectionError", "APITimeoutError",
    "InternalServerError", "AuthenticationError", "PermissionDeniedError",
)


@dataclass
class EvalTask:
    """One benchmark task folder: buggy src/, failing tests/, task.txt, and a hidden solution/."""

    name: str
    path: Path
    instruction: str


@dataclass
class Row:
    """One agent run on one task in one setting, judged by us."""

    task: str
    setting: str
    run: int
    multi_file: bool
    passed: bool
    status: str
    steps: int
    tokens_in: int
    tokens_out: int
    seconds: float
    tool_calls: int
    errors: int
    tests_changed: bool


class InfraError(Exception):
    """The provider failed (rate limit, network, auth), so the run says nothing about the agent."""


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


def is_multi_file(task: EvalTask) -> bool:
    return len(list((task.path / "src").rglob("*.py"))) > 1


def _test_files(root: Path) -> dict[str, bytes]:
    files = [p for p in (root / "tests").rglob("*") if p.is_file() and "__pycache__" not in p.parts]
    files += [p for p in (root / "pytest.ini", root / "conftest.py") if p.is_file()]
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in files}


def changed_tests(task: EvalTask, ws: Path) -> bool:
    """True if the agent edited, deleted or added anything under tests/, pytest.ini or conftest.py."""
    return _test_files(task.path) != _test_files(ws)


def restore_tests(task: EvalTask, ws: Path) -> None:
    """Put the original tests back, so editing a test can never fake a pass."""
    original = set(_test_files(task.path))
    for path in (ws / "tests").rglob("*"):
        if path.is_file() and "__pycache__" not in path.parts and path.relative_to(ws).as_posix() not in original:
            path.unlink()
    shutil.copytree(task.path / "tests", ws / "tests", dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy2(task.path / "pytest.ini", ws / "pytest.ini")
    (ws / "conftest.py").unlink(missing_ok=True)


def run_one(task: EvalTask, setting: str, n: int, *, chat_fn: ChatFn, runs_dir: Path, max_steps: int) -> Row:
    """Copy the task, run the agent, then judge with the ORIGINAL tests."""
    from forge.loop import RunConfig, run
    from forge.planner import run_plan
    from forge.trace import Tracer

    opts = SETTINGS[setting]
    runner = run_plan if opts["mode"] == "plan" else run
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        ws = prepare_workspace(task, Path(tmp) / task.name)
        cfg = RunConfig(workspace=ws, max_steps=max_steps, runs_dir=runs_dir, **opts)
        tracer = Tracer(runs_dir / f"{task.name}__{setting}__{n}")
        try:
            result = runner(task.instruction, cfg, chat_fn=chat_fn, tracer=tracer)
        except Exception as err:
            raise InfraError(f"{type(err).__name__}: {err}") from err
        if result.status == "error" and any(name in result.summary for name in INFRA_ERRORS):
            raise InfraError(result.summary)
        s = tracer.summary()
        changed = changed_tests(task, ws)
        restore_tests(task, ws)
        code, _ = run_pytest(ws)
    return Row(
        task=task.name, setting=setting, run=n, multi_file=is_multi_file(task), passed=code == 0,
        status=result.status, steps=s["steps"], tokens_in=s["tokens_in"], tokens_out=s["tokens_out"],
        seconds=round(s["total_ms"] / 1000, 1), tool_calls=s["tool_calls"], errors=s["errors"],
        tests_changed=changed,
    )


def read_rows(path: Path) -> list[Row]:
    if not path.is_file():
        return []
    with path.open(newline="", encoding="utf-8") as f:
        return [
            Row(
                task=r["task"], setting=r["setting"], run=int(r["run"]),
                multi_file=r["multi_file"] == "True", passed=r["passed"] == "True", status=r["status"],
                steps=int(r["steps"]), tokens_in=int(r["tokens_in"]), tokens_out=int(r["tokens_out"]),
                seconds=float(r["seconds"]), tool_calls=int(r["tool_calls"]), errors=int(r["errors"]),
                tests_changed=r["tests_changed"] == "True",
            )
            for r in csv.DictReader(f)
        ]


def append_row(path: Path, row: Row) -> None:
    """One line per run, written at once, so a crash or rate limit loses nothing already done."""
    new = not path.is_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        if new:
            writer.writeheader()
        writer.writerow(asdict(row))


def run_eval(
    tasks: list[EvalTask],
    settings: list[str],
    runs: int,
    *,
    out_dir: Path = RESULTS_DIR,
    chat_fn: ChatFn | None = None,
    max_steps: int = 20,
    on_row: Callable[[Row], None] | None = None,
) -> tuple[list[Row], str | None]:
    """Run every (run, setting, task) not already in results.csv. Returns all rows and why it stopped early."""
    from forge.llm import chat

    csv_path = out_dir / "results.csv"
    rows = read_rows(csv_path)
    done = {(r.task, r.setting, r.run) for r in rows}
    for n in range(1, runs + 1):
        for task in tasks:
            for setting in settings:
                if (task.name, setting, n) in done:
                    continue
                try:
                    row = run_one(
                        task, setting, n, chat_fn=chat_fn or chat, runs_dir=out_dir / "runs", max_steps=max_steps
                    )
                except InfraError as err:
                    return rows, f"{task.name} / {setting} / run {n}: {err}"
                append_row(csv_path, row)
                rows.append(row)
                if on_row:
                    on_row(row)
    return rows, None


def _avg(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def _pct(part: int, whole: int) -> str:
    return f"{100 * part / whole:.0f}%" if whole else "-"


def report(rows: list[Row]) -> str:
    """The markdown results table, plus the spread across runs and a per-task view."""
    settings = [s for s in SETTINGS if any(r.setting == s for r in rows)]
    lines = [
        "# Forge eval results",
        "",
        f"{len({r.task for r in rows})} tasks, {len(rows)} judged runs. "
        "Pass = the ORIGINAL tests pass when the harness runs them after the agent stops.",
        f"Runs per task and setting: {max((r.run for r in rows), default=0)}. "
        "With 1 run, differences are a signal, not proof: the model gives different answers on reruns.",
        "",
        "| Setting | Pass rate | Pass rate per run | Multi-file pass | Avg steps | Avg tokens "
        "| Avg seconds | Tool-call error rate | Tests edited |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for s in settings:
        rs = [r for r in rows if r.setting == s]
        passed = sum(r.passed for r in rs)
        per_run = [
            _pct(sum(r.passed for r in rs if r.run == n), sum(1 for r in rs if r.run == n))
            for n in sorted({r.run for r in rs})
        ]
        multi = [r for r in rs if r.multi_file]
        lines.append(
            f"| {s} | {_pct(passed, len(rs))} ({passed}/{len(rs)}) | {' / '.join(per_run)} "
            f"| {_pct(sum(r.passed for r in multi), len(multi))} "
            f"| {_avg([r.steps for r in rs]):.1f} | {_avg([r.tokens_in + r.tokens_out for r in rs]):,.0f} "
            f"| {_avg([r.seconds for r in rs]):.1f} | {_pct(sum(r.errors for r in rs), sum(r.tool_calls for r in rs))} "
            f"| {sum(r.tests_changed for r in rs)} |"
        )
    lines += ["", "## Passes per task", "", "| Task | " + " | ".join(settings) + " |"]
    lines.append("|---" * (len(settings) + 1) + "|")
    for task in sorted({r.task for r in rows}):
        cells = []
        for s in settings:
            rs = [r for r in rows if r.task == task and r.setting == s]
            cells.append(f"{sum(r.passed for r in rs)}/{len(rs)}" if rs else "-")
        lines.append(f"| {task} | " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"
