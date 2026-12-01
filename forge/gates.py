"""Gates and budget: what happens to every tool result before the model sees it.

Why this module exists:
- Budget: tool output can be huge (a long file, 300 lines of test failures). Sending all of
  it fills the model's context window and costs tokens, so we keep the start and the end.
- Gate: models are often confident and wrong. After any successful file change we run the
  tests OURSELVES and append one short line, so the model sees at once whether the edit
  worked, without having to remember to check.
"""

from __future__ import annotations

import re
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from forge.checks import checks_line
from forge.dispatch import ToolResult
from forge.llm import ToolCall
from forge.tools import Context

if TYPE_CHECKING:  # only for type hints; importing loop here for real would be a circular import
    from forge.loop import RunConfig

HEAD_SHARE = 0.6  # keep the first 60% of the budget from the start, the rest from the end
EDIT_TOOLS = {"write_file", "edit_file"}  # the tools that change files, so they trigger a gate
MAX_NAMES = 3  # failing test names shown in the gate line
_COUNT = re.compile(r"(\d+) (passed|failed|errors?)\b")


def truncate(text: str, limit: int) -> str:
    """Shorten `text` to about `limit` characters, keeping the head and the tail.

    Why the tail too: errors, tracebacks and test summaries usually appear at the END of
    output, so cutting only the end would throw away the most useful part.
    The marker says how much was cut, so the model knows the output is incomplete.
    """
    if limit <= 0:
        raise ValueError("limit must be a positive number of characters")
    if len(text) <= limit:
        return text
    head = int(limit * HEAD_SHARE)
    tail = limit - head
    cut = len(text) - head - tail
    return f"{text[:head]}\n[... {cut} characters cut ...]\n{text[-tail:]}"


@dataclass
class GateResult:
    """The outcome of one automatic test run."""

    passed: int = 0
    failed: int = 0
    errors: int = 0
    failing: list[str] = field(default_factory=list)  # names of failing tests, e.g. ["test_add"]
    line: str = ""  # the one line appended to the model's tool result


def run_gate(ctx: Context) -> GateResult:
    """Run the whole test suite in the workspace and summarise it in one short line.

    Unlike the run_tests tool this does NOT use -x: we want the full pass/fail count.
    """
    command = [sys.executable, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider"]
    try:
        done = subprocess.run(
            command, cwd=ctx.workspace, capture_output=True, text=True, timeout=ctx.command_timeout
        )
    except subprocess.TimeoutExpired:
        return GateResult(line=f"GATE: tests did not finish within {ctx.command_timeout}s")
    if done.returncode == 5:  # pytest's exit code for "no tests collected"
        return GateResult(line="GATE: no tests found")
    return _parse(done.stdout + done.stderr)


def _parse(output: str) -> GateResult:
    """Read pytest's summary line ('1 failed, 4 passed in 0.1s') and its FAILED lines."""
    lines = [line for line in output.splitlines() if line.strip()]
    summary = next((line for line in reversed(lines) if _COUNT.search(line)), "")
    counts = {"passed": 0, "failed": 0, "error": 0}
    for number, word in _COUNT.findall(summary):
        counts["error" if word.startswith("error") else word] = int(number)

    # Lines like "FAILED test_calc.py::test_add - assert 6 == 5" -> "test_add"
    failing = [
        line.split("::")[-1].split(" - ")[0].strip()
        for line in lines
        if line.startswith(("FAILED ", "ERROR "))
    ]

    parts = [f"{counts['passed']} passed", f"{counts['failed']} failed"]
    if counts["error"]:
        parts.append(f"{counts['error']} errors")
    line = "GATE: " + ", ".join(parts)
    if failing:
        more = f", +{len(failing) - MAX_NAMES} more" if len(failing) > MAX_NAMES else ""
        line += f" ({', '.join(failing[:MAX_NAMES])}{more})"
    if not summary:
        line = "GATE: could not read the test results"
    return GateResult(counts["passed"], counts["failed"], counts["error"], failing, line)


def after_tool(
    call: ToolCall,
    result: ToolResult,
    cfg: RunConfig,
    ctx: Context,
    log: Callable[..., Any] | None = None,
    checks: Callable[[], list[str]] | None = None,
) -> str:
    """Build the exact text the model will read for one tool call.

    1) Truncate the output to cfg.output_budget.
    2) If gates are on and a file-changing tool succeeded, run the tests and append the
       gate line AFTER truncating, so the verdict is never cut off.
    3) If `checks` is given, run the change checks (T17) and append a CHECKS line if any warn.
    `log(event, **fields)` records each gate in the trace (the loop passes its emit()).
    """
    output = truncate(result.output, cfg.output_budget)
    if cfg.gates and result.ok and call.name in EDIT_TOOLS:
        gate = run_gate(ctx)
        if log is not None:
            log("gate", tool=call.name, passed=gate.passed, failed=gate.failed,
                errors=gate.errors, failing=gate.failing, line=gate.line)
        output = f"{output}\n{gate.line}"
    if checks is not None and result.ok and call.name in EDIT_TOOLS:
        warnings = checks()
        if log is not None:
            log("checks", tool=call.name, warnings=warnings)
        if line := checks_line(warnings):
            output = f"{output}\n{line}"
    return output
