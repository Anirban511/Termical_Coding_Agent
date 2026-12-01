"""Terminal entrypoint for Forge using Typer.

Exposes the 4 core subcommands:
- run: Executes the agent on a coding task.
- tools: Lists the registered tools available to the model.
- serve: Runs the MCP server over stdio for external clients.
- eval: Evaluates agent performance across benchmark tasks.
"""

import sys
from pathlib import Path
from typing import Optional
import typer
from rich.console import Console
from rich.table import Table

app = typer.Typer(
    name="forge",
    help="Forge: A terminal AI coding agent built from scratch.",
    no_args_is_help=True,
)
console = Console()


@app.command()
def run(
    task: str = typer.Argument(..., help="Task instruction for the agent to execute"),
    workspace: Path = typer.Option(
        Path("."),
        "--workspace",
        "-w",
        help="Workspace directory the agent is restricted to",
        exists=True,
        file_okay=False,
    ),
    gates: bool = typer.Option(
        True,
        "--gates/--no-gates",
        help="Run automatic test verification after edits",
    ),
    mode: str = typer.Option(
        "react",
        "--mode",
        "-m",
        help="Execution mode: react (step-by-step) or plan (plan-and-execute)",
    ),
    max_steps: int = typer.Option(25, "--max-steps", min=1, help="Stop after this many model calls"),
    repo_map: bool = typer.Option(True, "--map/--no-map", help="Repo-map tools and change checks after edits"),
) -> None:
    """Run the coding agent on a task."""
    from forge.loop import RunConfig, new_run_dir, run as run_react
    from forge.planner import run_plan
    from forge.trace import Tracer

    _utf8_output()
    runners = {"react": run_react, "plan": run_plan}
    if mode not in runners:
        console.print(f"Unknown --mode {mode!r}. Use react or plan.", style="red", markup=False)
        raise typer.Exit(code=2)

    cfg = RunConfig(workspace=workspace, max_steps=max_steps, gates=gates, mode=mode, repo_map=repo_map)  # type: ignore[arg-type]
    tracer = Tracer(new_run_dir(cfg.runs_dir))
    console.print(f"[bold green]Forge run:[/bold green] {task}")
    console.print(
        f"[dim]workspace={workspace.resolve()}  mode={mode}  max_steps={max_steps}  gates={gates}[/dim]"
    )

    result = runners[mode](task, cfg, tracer=tracer, on_event=_print_event)

    colour = "green" if result.status == "finished" else "red"
    s = tracer.summary()
    console.rule(f"[bold {colour}]{result.status}[/bold {colour}]")
    console.print(result.summary, markup=False)
    console.print(
        f"[dim]steps={s['steps']}  tool_calls={s['tool_calls']}  errors={s['errors']}  "
        f"tokens={s['tokens_in']}/{s['tokens_out']}  time={s['total_ms'] / 1000:.1f}s  "
        f"trace={tracer.path}[/dim]"
    )
    if result.status != "finished":
        raise typer.Exit(code=1)


def _utf8_output() -> None:
    """Model text can contain characters (e.g. U+2011, a non-breaking hyphen) that the old
    Windows console code page cannot encode; printing one would crash the whole run.
    Switch stdout to UTF-8 and replace anything still unprintable instead of crashing."""
    if hasattr(sys.stdout, "reconfigure"):  # real consoles yes; test capture streams may not
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def _print_event(event: str, **f: object) -> None:
    """Show one trace event in the terminal. Keeps all printing out of loop.py."""
    if event == "llm_call":
        console.rule(f"[bold]step {f['step']}[/bold]  [dim]{f['tokens_in']} in / {f['tokens_out']} out[/dim]")
        if f.get("text"):
            console.print(str(f["text"]).strip(), style="italic", markup=False)
    elif event == "tool_call":
        mark = "[green]ok[/green]" if f["ok"] else "[red]error[/red]"
        console.print(f"[cyan]> {f['name']}[/cyan] {mark}  [dim]{f['latency_ms']}ms[/dim]")
        console.print(f"  args: {f['arguments']}", style="dim", markup=False, highlight=False)
        # The gate line is printed by its own "gate" event, so leave it out of the preview.
        lines = [line for line in str(f["output"]).splitlines() if not line.startswith(("GATE:", "CHECKS:"))]
        preview = "\n".join("  " + line for line in lines[:6])
        more = f"\n  ... ({len(lines) - 6} more lines)" if len(lines) > 6 else ""
        console.print(preview + more, style="dim", markup=False, highlight=False)
    elif event == "gate":
        colour = "green" if f["passed"] and not f["failed"] and not f["errors"] else "yellow"
        console.print(f"  {f['line']}", style=f"bold {colour}", markup=False, highlight=False)
    elif event == "checks" and f["warnings"]:
        console.print(f"  CHECKS: {'; '.join(f['warnings'])}", style="bold yellow", markup=False, highlight=False)  # type: ignore[arg-type]
    elif event == "plan":
        title = "New plan (re-planned after a failed step)" if f["replan"] else "Plan"
        console.print(f"[bold magenta]{title}[/bold magenta]")
        for n, step in enumerate(f["steps"], 1):  # type: ignore[arg-type]
            console.print(f"  {n}. {step}", markup=False)
    elif event == "error":
        console.print(str(f["message"]), style="red", markup=False)


@app.command()
def tools() -> None:
    """List all registered agent tools."""
    import forge.tools  # noqa: F401  (importing runs the @tool decorators, filling REGISTRY)
    from forge.registry import REGISTRY

    table = Table(title="Registered tools")
    table.add_column("Tool", style="bold cyan")
    table.add_column("Arguments")
    table.add_column("Description")
    for spec in REGISTRY.values():
        table.add_row(spec.name, ", ".join(spec.args_model.model_fields), spec.description)
    console.print(table)


@app.command()
def serve(
    workspace: Path = typer.Option(
        Path("."), "--workspace", "-w", help="Folder the tools may use", exists=True, file_okay=False
    ),
    config: Path = typer.Option(Path("forge.toml"), "--config", help="Allowlist and audit log settings"),
) -> None:
    """Start the Model Context Protocol (MCP) server over stdin/stdout."""
    from forge.mcp_server import main

    main(workspace, config)


@app.command(name="eval")
def run_eval(
    tasks: Optional[int] = typer.Option(None, "--tasks", "-t", min=1, help="Only the first N tasks"),
    runs: int = typer.Option(1, "--runs", "-r", min=1, help="Repetitions of every task in every setting (~10k tokens per run)"),
    settings: str = typer.Option("gates,no-gates,plan,gates+map", "--settings", "-s", help="Comma-separated settings"),
    max_steps: int = typer.Option(20, "--max-steps", min=1, help="Model-call limit per run"),
    out: Path = typer.Option(Path("results"), "--out", help="Folder for results.csv, results.md and traces"),
    fresh: bool = typer.Option(False, "--fresh", help="Delete old results instead of resuming"),
    only: str = typer.Option("", "--only", help="Comma-separated task name prefixes, e.g. 15,16,17"),
) -> None:
    """Run every task in every setting, judge with pytest, and write the results table."""
    from forge.evals import SETTINGS, Row, load_tasks, report, run_eval

    _utf8_output()
    chosen = [s.strip() for s in settings.split(",") if s.strip()]
    unknown = [s for s in chosen if s not in SETTINGS]
    if unknown or not chosen:
        console.print(f"Unknown setting(s) {unknown}. Use: {', '.join(SETTINGS)}", style="red", markup=False)
        raise typer.Exit(code=2)
    prefixes = tuple(p.strip() for p in only.split(",") if p.strip())
    task_list = [t for t in load_tasks() if not prefixes or t.name.startswith(prefixes)][:tasks]
    if not task_list:
        console.print(f"No task matches --only {only!r}.", style="red", markup=False)
        raise typer.Exit(code=2)
    if fresh:
        (out / "results.csv").unlink(missing_ok=True)
    total = len(task_list) * len(chosen) * runs
    console.print(
        f"[bold magenta]Forge eval:[/bold magenta] {len(task_list)} tasks x {chosen} x {runs} runs = {total}"
        f"  (~{total * 10}k tokens)"
    )

    def show(row: Row) -> None:
        mark = "[green]PASS[/green]" if row.passed else "[red]FAIL[/red]"
        console.print(
            f"{mark} {row.task:<22} {row.setting:<9} run {row.run}  status={row.status:<10} "
            f"steps={row.steps:<3} tokens={row.tokens_in + row.tokens_out:<6} {row.seconds}s"
        )

    rows, stopped = run_eval(task_list, chosen, runs, out_dir=out, max_steps=max_steps, on_row=show)
    wanted = {(t.name, s, n) for t in task_list for s in chosen for n in range(1, runs + 1)}
    rows = [r for r in rows if (r.task, r.setting, r.run) in wanted]
    (out / "results.md").parent.mkdir(parents=True, exist_ok=True)
    (out / "results.md").write_text(report(rows), encoding="utf-8")
    console.print(report(rows), markup=False)
    if stopped:
        console.print(f"Stopped early, provider problem: {stopped}", style="yellow", markup=False)
        console.print("Run the same command again later to resume; finished runs are kept.", style="yellow")
        raise typer.Exit(code=1)


if __name__ == "__main__":
    app()
