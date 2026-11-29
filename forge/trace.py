"""Trace logger: writes every event of a run as one JSON line, and adds up a summary.

Why this module exists: when a run fails, you need to see exactly what the model asked
for, what each tool returned, and where the time and tokens went. The trace is that record
(observability). The eval runner (T13) also reads `summary()` for its results table.

Event names the loop (T6) will use, and what `summary()` counts from them:
- "llm_call"  with tokens_in, tokens_out   -> steps +1, tokens added up
- "tool_call" with name, ok, latency_ms    -> tool_calls +1, errors +1 if ok is False
- "error"     with message                 -> errors +1
Any other event ("run_start", "gate", "run_end", ...) is written but not counted.
Never log the API key: only pass fields that are safe to keep in a file.
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

RESERVED = ("ts",)  # "event" needs no check: Python itself refuses log("x", event=...)


class Tracer:
    """Append-only event log for one run, stored at `run_dir/trace.jsonl`."""

    def __init__(self, run_dir: Path) -> None:
        self.path = Path(run_dir) / "trace.jsonl"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._start = time.perf_counter()  # for total_ms: wall-clock time of the whole run
        self._totals = {"steps": 0, "tool_calls": 0, "errors": 0, "tokens_in": 0, "tokens_out": 0}

    def log(self, event: str, **fields: Any) -> None:
        """Append one event as ONE line of JSON, so a crash can never leave a half-written file."""
        clash = [key for key in RESERVED if key in fields]
        if clash:
            raise ValueError(f"Trace fields cannot be named {clash}; those keys are reserved.")
        record = {
            "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "event": event,
            **fields,
        }
        # json.dumps escapes newlines inside strings as \n, so the record stays on one line.
        # default=str turns values JSON cannot store (like Path) into text instead of crashing.
        line = json.dumps(record, ensure_ascii=False, default=str)
        with self.path.open("a", encoding="utf-8") as f:  # "a" = append, never overwrite
            f.write(line + "\n")
        self._count(event, fields)

    def _count(self, event: str, fields: dict[str, Any]) -> None:
        """Update the running totals that summary() reports."""
        if event == "llm_call":
            self._totals["steps"] += 1
            self._totals["tokens_in"] += int(fields.get("tokens_in", 0))
            self._totals["tokens_out"] += int(fields.get("tokens_out", 0))
        elif event == "tool_call":
            self._totals["tool_calls"] += 1
            if not fields.get("ok", True):
                self._totals["errors"] += 1
        elif event == "error":
            self._totals["errors"] += 1

    def summary(self) -> dict[str, int]:
        """Totals for the run so far: what the CLI prints at the end and the eval table uses."""
        total_ms = int((time.perf_counter() - self._start) * 1000)
        return {**self._totals, "total_ms": total_ms}
