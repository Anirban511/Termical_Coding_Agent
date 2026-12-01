# Forge: a terminal coding agent, built from scratch

[![ci](https://github.com/Anirban511/Termical_Coding_Agent/actions/workflows/ci.yml/badge.svg)](https://github.com/Anirban511/Termical_Coding_Agent/actions/workflows/ci.yml)

Forge is an AI coding agent that runs in your terminal. Give it a task like *"the invoice total is one
cent short, make the tests pass"*: it reads the code, edits files, runs the tests and stops when the job
is done or a limit is hit. It is written in plain Python with no agent framework. The loop, tool
registry, dispatcher, test gates, planner, repo map, change checks, an MCP server and an eval harness
are all hand-written, so every decision is visible and tested. It works with any OpenAI-compatible
model (Groq, OpenAI, Gemini, local Ollama), configured in `.env`.

## Architecture

```mermaid
flowchart LR
    U[you] -->|task| CLI
    CLI --> L[Harness loop<br/>ReAct or plan mode]
    L <-->|messages + tool menu| M[LLM]
    L -->|tool call| D[Dispatcher<br/>validate, timeout, errors as text]
    D --> R[Tool registry<br/>9 tools, Pydantic schemas]
    R --> T[Tools<br/>sandboxed to the workspace]
    D -->|result| G[Gate + budget + change checks]
    G -->|GATE / CHECKS lines| L
    L --> TR[Trace JSONL]
    R --> MCP[MCP server<br/>JSON-RPC over stdio, allowlist + audit]
    E[Eval runner] -->|copies task, runs agent,<br/>judges with original tests| L
```

| Part | File | What it does |
|---|---|---|
| Loop | `forge/loop.py` | Ask the model, run the tools it picks, feed results back, stop on `finish`, a step limit or an error |
| Planner | `forge/planner.py` | Plan mode: JSON plan validated by Pydantic, each step run as a small loop, one re-plan on failure |
| Tools | `forge/tools.py`, `forge/registry.py`, `forge/dispatch.py` | read, write, edit (exact text), list, grep, run tests, find dependents, related tests, finish. Paths cannot leave the workspace; commands have timeouts |
| Gate | `forge/gates.py` | After every successful edit, Forge runs the tests itself and appends `GATE: 3 passed, 1 failed (test_x)` |
| Repo map | `forge/repomap.py` | Import graph from `ast`: who depends on a file, which tests cover it, import cycles |
| Change checks | `forge/checks.py` | Compares the workspace with a start snapshot: tests removed or weakened, new import cycle, new package, out-of-scope files |
| MCP server | `forge/mcp_server.py`, `forge/jsonrpc.py` | The same tools for any MCP client (spec 2026-07-28, stateless), read-only allowlist in `forge.toml`, every call audited |
| Evals | `forge/evals.py`, `evals/tasks/` | 20 bug-fix tasks (6 multi-file), judged by re-running the original tests |

## Install

One command, no Docker and no clone needed (requires [uv](https://docs.astral.sh/uv/)):

```bash
uv tool install git+https://github.com/Anirban511/Termical_Coding_Agent.git
forge --help
```

Forge reads `FORGE_BASE_URL`, `FORGE_API_KEY` and `FORGE_MODEL` from the environment or from a `.env`
file in the folder where you run it. `pipx install git+https://github.com/Anirban511/Termical_Coding_Agent.git`
works too.

## Quick start (from source)

```bash
git clone https://github.com/Anirban511/Termical_Coding_Agent.git forge && cd forge
uv sync
cp .env.example .env          # set FORGE_BASE_URL, FORGE_API_KEY, FORGE_MODEL
uv run forge tools            # the 9 tools the model can call
uv run forge run "Fix the failing test" --workspace examples/toy_bug
git checkout -- examples/toy_bug   # the bug is committed on purpose; reset it after a run
```

Other commands:

```bash
uv run forge run "<task>" -w <dir> --mode plan      # plan-and-execute
uv run forge run "<task>" -w <dir> --no-gates --no-map
uv run forge serve -w <dir>                          # MCP server on stdin/stdout
uv run forge eval --tasks 3 --settings gates         # ~10k tokens per run; resumes if stopped
uv run pytest -q                                     # 160 tests, fake model, no API key
```

With Docker (the key is passed at run time, never baked into the image):

```bash
docker build -t forge .
docker run --rm forge tools
docker run --rm --env-file .env -v "$PWD/results:/app/results" forge eval --tasks 3 --settings gates
```

## Results

Model: `openai/gpt-oss-120b` on Groq. A run **passes** only if the task's **original** tests pass when
the harness runs them after the agent stops; edited tests are put back first, so changing a test cannot
fake a pass.

**Single-file tasks 01–10** (`results/results.md`)

| Setting | Pass | Avg steps | Avg tokens | Avg seconds | Tool-call error rate |
|---|---|---|---|---|---|
| ReAct + gate | 10/10 | 5.3 | 6,850 | 24 | 7% |
| ReAct, no gate | 10/10 | 6.7 | 9,324 | 38 | 12% |
| Plan + gate | 9/10 | 11.4 | 15,647 | 60 | 9% |

- The gate gave the same pass rate with **27% fewer tokens** and 1.4 fewer steps: the model no longer
  spends calls re-running tests to check its own edit.
- Plan mode cost 2.3x the tokens on bugs this small. Its one fail was a provider rejection during
  planning (the model called a tool when none were offered), not a wrong fix.

**Multi-file tasks 15–20, with and without repo map + change checks** (`results/multi-file/results.md`):
4 of 12 runs done so far (tasks 15–16: all pass; the map added ~1 step and ~3k tokens, and the model did
not call the map tools). The Groq free tier allows 200k tokens per rolling 24 hours, so the remaining
runs are pending; `forge eval` resumes where it stopped.

## Design choices

- **No framework.** The loop is ~200 lines. Owning it made the gate, budget, plan mode and checks
  straightforward to add and to test with a scripted fake model.
- **The harness judges, not the model.** The gate and the eval both run pytest themselves; the model's
  "done" is recorded but never trusted.
- **Errors are text for the model, crashes for us.** Bad arguments, wrong paths and provider rejections
  (invented tool names, invalid JSON arguments) are explained to the model and cost one step; our own
  bugs fail loudly in tests.
- **Context budget.** Tool output is cut to a fixed size, keeping the start and the end (where tracebacks
  and test summaries are), so one huge file cannot flood the context.
- **Fixed-rule checks, not LLM review.** Checks are deterministic, free and unit-tested; they warn, and a
  human reviewer decides.
- **MCP least privilege.** Only read-only tools are exposed by default; blocked calls are protocol
  errors and are audited.

## Known limits

- **Python projects and pytest only.** The gate, the eval judge and the repo map assume pytest and `.py` files.
- **Repo map** reads Python files with `ast`. It sees `import x`, `from x import y`, relative imports, and
  `importlib.import_module("x")` or `__import__("x")` with a fixed name. Imports whose name is computed
  at runtime are invisible. Imports under `if TYPE_CHECKING:` are ignored (they never run). Imports inside
  functions count as dependencies but not as import cycles, since they run later. Files with a syntax
  error are skipped and named in the tool's output.
- **Out-of-scope check** only works when the task names a file, module, function or class; otherwise it
  is skipped rather than flagging every change.
- **Sandbox** is a path check plus timeouts, not an OS sandbox: `run_tests` executes the workspace's code.
  Run untrusted repos inside Docker.
- **No network tools, no package installs, no web UI.**

## Project layout

```
forge/        the agent (loop, planner, tools, gates, repo map, checks, MCP server, evals, CLI)
tests/        160 unit tests, all with a fake model
evals/tasks/  20 bug-fix tasks: buggy src/, failing tests/, task.txt, hidden solution/
results/      eval CSVs and reports (traces are gitignored)
scripts/      task fairness checker, MCP client demo
docs/         TASKS.md (build plan), LOG.md (what was built, what broke), ARCHITECTURE.md
```
