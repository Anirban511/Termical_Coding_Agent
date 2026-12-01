# Build log

One block per finished task. Keep each line short.

## Template
- Date:
- Task:
- Built:
- Broke:
- Learned:

## Entries
- Date: 2026-11-23
- Task: T0 Setup
- Built: Project layout, .gitignore, .env.example, pyproject.toml, forge/ package stubs, Typer CLI with 4 commands (run, tools, serve, eval), test_cli.py.
- Broke: Standard pip editable install without isolation failed trying to connect to PyPI; resolved with --no-build-isolation --no-deps.
- Learned: Isolated wheel builds in sandboxed/offline environments require using pre-installed build tools without network lookup.


- Date: 2026-11-28
- Task: T1 LLM client
- Built: forge/llm.py — load_settings() from .env, chat() wrapper returning LLMReply/ToolCall, one retry on network error, 0 tokens if usage missing; live call to Groq openai/gpt-oss-120b works (73 in / 39 out).
- Broke: .venv inside OneDrive became cloud placeholders and uv could not reinstall; moved venv outside OneDrive via a junction. say_hi.py crashed printing an emoji on the cp1252 console; fixed with UTF-8 stdout.
- Learned: OpenAI-compatible APIs let one wrapper serve Groq/OpenAI/Ollama by changing .env only; a fake client makes the wrapper testable with no network.

- Date: 2026-11-28
- Task: T2 Tool registry (speed mode)
- Built: forge/registry.py — ToolSpec, REGISTRY dict, @tool decorator (rejects duplicate names), openai_schemas(allow) building the tools= menu from Pydantic; 6 tests + scripts/registry_demo.py.
- Broke: ran the demo from inside scripts/, so the path became scripts/scripts/...; run commands from the project root.
- Learned: a decorator with arguments is tool(...)(fn); the registry does two jobs: shows the model the menu and maps a tool name back to real code.

- Date: 2026-11-28
- Task: T3 The 7 tools
- Built: forge/tools.py — Context, safe_path, ToolError and read_file/write_file/edit_file/list_dir/grep/run_tests/finish registered with @tool; `forge tools` prints the menu; 18 tool tests.
- Broke: nothing major; chose ToolError (model's mistake) vs other exceptions (our bug) so T4 can report them differently.
- Learned: one safe_path choke point guards every tool; exact-once edits and a pytest timeout are limits the model cannot talk its way around.

- Date: 2026-11-29
- Task: T4 Dispatcher (speed mode)
- Built: forge/dispatch.py — ToolResult and dispatch(): known/allowed -> valid JSON -> Pydantic validation -> run; ToolError and crashes become ok=False text; latency always measured; 9 tests.
- Broke: nothing; noted limit: timeouts only cover subprocess tools, a pure-Python tool that loops forever cannot be stopped.
- Learned: dispatch returns a ToolResult once, at the end, on every path; the loop (not the dispatcher) sends it to the model.

- Date: 2026-11-30
- Task: T5 Trace logger
- Built: forge/trace.py — Tracer.log() appends one UTC-stamped JSON line per event to trace.jsonl; summary() totals steps, tool calls, errors, tokens, total_ms; 6 tests.
- Broke: a test passed event= as a field; Python itself refuses that (it is log()'s own parameter), so only "ts" needs a reserved-name check.
- Learned: append-only JSONL survives crashes; the trace is for humans and evals, never sent to the model.

- Date: 2026-11-30
- Task: T6 Harness loop (speed mode)
- Built: forge/loop.py — RunConfig/RunResult, run(): chat -> append assistant msg -> dispatch each call -> tool msg with same tool_call_id; stops on finish, no tool calls, LLM error, max_steps; `forge run` prints each step; 10 fake-model tests.
- Broke: first live run printed rich tags literally (markup=False); model sent line_start/line_end (unknown fields are ignored by Pydantic) and ended by plain text instead of finish.
- Learned: live Groq gpt-oss-120b fixed the toy off-by-one in 6 steps, 5 tool calls, 6237/233 tokens, 5.4s.

- Date: 2026-11-30
- Task: T7 Gates and budget (speed mode)
- Built: forge/gates.py — truncate() keeps 60% head / 40% tail with a cut marker; run_gate() runs full pytest and after_tool() appends "GATE: x passed, y failed (names)" after successful write/edit, logged to the trace; --no-gates works; 15 tests.
- Broke: gpt-oss-120b sometimes calls an invented tool (repo_browser.search) and Groq rejects the reply with HTTP 400 before Forge sees it, ending the run; loop now treats that as a model mistake: one step used, valid tool names sent back.
- Learned: same 2-bug toy: gates off 11 steps / 14.9k tokens with 5 manual run_tests calls; gates on 7-8 steps / 8-9.7k tokens, the gate told the model which test still failed.

- Date: 2026-11-30
- Task: T8 First end-to-end demo (speed mode)
- Built: examples/toy_bug (calc.add off-by-one + test_calc.py); pyproject: testpaths=["tests"] so our suite skips the demo, packages=["forge"] so runs/ is not seen as a package.
- Broke: model text contained U+2011 (non-breaking hyphen); the cp1252 Windows console crashed forge run -> CLI now switches stdout to UTF-8 with errors="replace".
- Saw 1: gates on and off both fixed it in 6 steps / ~6.5k tokens: with one bug the first edit is right, so the gate has nothing new to say (T7's 2-bug toy is where it saved steps).
- Saw 2: the trace shows edit_file -> "GATE: 1 passed, 0 failed", yet the model still called run_tests at step 5: it ignores the gate line; the system prompt should say GATE lines are already test results.
- Saw 3: both runs ended reason=no_tool_calls (plain text), never the finish tool, same as T6: the summary still arrives, but finish is not being used.

- Date: 2026-11-30
- Task: T9 Planner (speed mode)
- Built: forge/planner.py: Plan (1-8 non-empty steps, Pydantic), make_plan (JSON only, no tools offered, file listing given, one retry with the exact error), run_plan (each step = fresh ReAct run, max 8 calls, summaries passed forward, re-plan once, max_steps caps ALL calls incl. planning, TASK DONE ends early); forge run --mode plan; system prompt now says GATE is the test result; 14 tests.
- Broke: 1st live plan was tool names ("list_dir", "write_file ... if needed") -> prompt asks for goals; steps ignored their scope (step 2 fixed the bug) and later steps re-checked done work until max_steps -> TASK DONE marker (also matched in **bold**); flaky T4 timeout test (993 ms < 1000 on Windows) -> allow >= 900.
- Learned: toy bug, plan mode: 22 calls/23k tokens (tool-name plan) -> max_steps (goal plan) -> 14 calls/16k tokens with TASK DONE; ReAct did it in 6 calls/6.5k. Each step is a fresh conversation, so it re-reads files: plan mode costs more on tiny tasks. Groq free tier slowed calls to 7-15 s late in long runs.

- Date: 2026-12-01
- Task: T10 JSON-RPC core (speed mode)
- Built: forge/jsonrpc.py: handle_line(line, methods) -> one reply line or None; codes -32700 parse, -32600 invalid request (non-object, jsonrpc!="2.0", bad method/id/params types, bool id), -32601 unknown method, -32602 InvalidParams/ValidationError/array params, -32603 any other exception or unserializable result; notifications never get a reply, even on error; 17 tests.
- Broke: nothing; chose ensure_ascii=True because U+2028 (line separator) left raw would split the line for some readers.
- Learned: no I/O in handle_line = protocol logic testable with plain strings; T11 only adds the stdin/stdout loop.

- Date: 2026-12-01
- Task: T11 MCP server + governance (speed mode)
- Built: forge/mcp_server.py: server/discover, tools/list, tools/call on the same registry + dispatch; every request needs _meta protocolVersion + clientCapabilities (-32602 if missing, -32022 + supported list if unsupported); results carry resultType "complete" + serverInfo; forge.toml allowlist (no file = read-only, unknown tool name = crash at start); audit.jsonl line per call incl. blocked; forge serve (UTF-8 pipes, "
" newlines, logs to stderr); scripts/mcp_client.py; jsonrpc RpcError for custom codes; 16 tests incl. a real subprocess. Added T16 repo map + T17 change checks to TASKS, before T14.
- Broke: the old `serve` stub printed to stdout via rich, which would corrupt the protocol; now only JSON lines reach stdout (a subprocess test checks it).
- Learned: spec 2026-07-28 is stateless (no initialize); unknown tool = protocol error (-32602) but bad tool arguments = normal result with isError true, so the model can read and fix them (same split as T4).

- Date: 2026-12-01
- Task: T12 The 20 eval tasks (speed mode)
- Built: evals/tasks/01-20, each src/ + tests/ + task.txt (bug report style, no hint of the fix) + pytest.ini (pythonpath=src) + solution/ (src only). 14 single-file (off-by-one, wrong operator, mutable default, empty input, sort key, ...), 6 multi-file for T16/T17: bug 2 imports away from the failing test (15, 20), a real circular import (17), fix belongs in the caller not the callee (16), tempting wrong fixes to shared constants/config that a guard test in another file catches (18, 19, 20). forge/evals.py (load_tasks, prepare_workspace without solution/task.txt, apply_solution, run_pytest); scripts/check_eval_tasks.py: 20/20 fail before (exit 1) and pass with the solution (exit 0); 4 tests.
- Broke: tasks 02 and 20 still failed WITH the solution: the fix kept the file size ('+'->'-', '*'->'/') and copytree kept the old mtime, so Python reused the stale __pycache__ .pyc. Same risk for the agent (same-size edit within the same second). Fix: python -B (no .pyc) in the eval judge, the gate and run_tests; regression test added.
- Learned: the checking script paid off at once: a judge that silently runs stale code would have made every eval number wrong.

- Date: 2026-12-01
- Task: T13 Eval runner + report
- Built: run_eval in forge/evals.py: copy task (no solution) -> run agent (gates / no-gates / plan) -> record if tests were edited -> restore ORIGINAL tests -> pytest judges. One CSV row per run, resumable; provider failures (429, network, auth) stop the eval and record nothing. report(): pass rate, per-run spread, multi-file pass, steps, tokens, seconds, error rate, tests edited, per-task table. `forge eval` CLI. 8 tests with a scripted fake model.
- Broke: rmtree(ignore_errors=True) silently failed on Windows -> copytree crashed; now overwrite in place + delete extras. pytest collected the imported helper `tests_changed` as a test (name starts with "test") -> renamed changed_tests. Groq 8k tokens/min 429 -> SDK max_retries=8. Then the 200k tokens/DAY limit stopped the full eval at 30/180 runs: I did not check tokens/run x runs against the daily limit before starting.
- Learned: estimate eval cost (runs x tokens/run vs provider limits) BEFORE launching. Results (10 single-file tasks, n=1): gates 10/10, 5.3 steps, 6.9k tokens; no-gates 10/10, 6.7 steps, 9.3k tokens (gates = 27% fewer tokens); plan 9/10, 11.4 steps, 15.6k tokens. Plan's 1 fail was a provider 400 (model called a tool while planning with no tools), not a wrong fix.

- Date: 2026-12-01
- Task: T16 Repo map
- Built: forge/repomap.py: build_map(root, files) parses each .py once with ast -> RepoMap.imports (file -> workspace files it imports; absolute, relative, src/ layout, import_module("x")), top_level (import-time only, for cycles), skipped (syntax errors). dependents() = reverse graph + walk (direct and indirect), related_tests() = tests among them, cycles() = Tarjan strongly connected components. Tools find_dependents and related_tests (agent + MCP read-only allowlist). README limits. 12 tests incl. real tasks 15 and 17 (cycle found, gone after the fix).
- Broke: first version saw no tests for task 17: its test uses importlib.import_module("app.models"), invisible to a plain import scan. Added literal import_module/__import__ calls.
- Learned: TYPE_CHECKING imports and imports inside functions do not run at import time, so they must not count as cycles, or task 17's correct fix would still be flagged.

- Date: 2026-12-01
- Task: T17 Change checks
- Built: forge/checks.py: snapshot at run start (file hashes, test names + assert counts via ast, package names from requirements*.txt/pyproject, repo map); after each successful edit compare() runs 4 rules: tests removed/weakened, new import cycle, new dependency, out of scope (changed .py not connected to a file the task names; skipped if it names none). CHECKS line after the GATE line + `checks` trace event. RunConfig.repo_map switches T16 tools + T17 checks together (--map/--no-map); plan mode keeps one snapshot from before step 1. Eval setting gates+map, `forge eval --only`, token estimate printed before a run. Loop now also recovers when the provider rejects tool-call arguments that are not valid JSON.
- Broke: requirements.txt change warned twice (dependency + out of scope) -> scope judges .py files only. Eval: 2 of 3 runs ended on Groq 400 "Failed to parse tool call arguments as JSON" (model mistake, now recovered like an invented tool name). Daily token limit stopped the with/without eval at 3/12 runs. Eval traces under results/multi-file/runs were not gitignored -> results/**/runs/.
- Learned: "tests pass" can be gamed; fixed rules compared with a start snapshot catch it without tokens. Partial result (task 15): gates 7 steps / 10.5k tokens, gates+map 8 steps / 14.1k tokens, both pass; n=1, not a conclusion.

- Date: 2026-12-02
- Task: T14 Ship
- Built: README (pitch, mermaid architecture, file table, install, quick start, Docker, results, design choices, limits), Dockerfile (python 3.12 slim + uv, deps layer before code, entrypoint forge), .dockerignore (.env never in the image), CI (160 tests with fake model + task checker + docker build and `forge tools`). `.env` is now found from the folder where forge runs (find_dotenv(usecwd=True)), so `uv tool install git+...` works as a one-command install.
- Broke: push rejected: token lacked `workflow` scope (owner pushed ci.yml). Docker commands run from C:\Windows\system32 found no Dockerfile/.env. My shell needed Docker's bin folder on PATH (docker-credential-desktop). Demo recording hit the Groq daily token limit.
- Learned: CI proves a fresh clone builds and passes; Docker proves it runs anywhere; the key is passed at run time, never baked in.

## Revise
Interview questions I answered weakly (add them here during the quiz step):
- T2: Why generate the JSON Schema from Pydantic? (one model = schema the model sees AND validation of its args; cannot drift)
- T2: What makes a good tool description? (what it does, when to use, when NOT to vs similar tools, limits/output format)
- T3: Why exact-text edit_file? (rewrite wastes tokens + model silently changes other lines; exactly-one match = never an ambiguous spot)
- T3: How is /etc/passwd blocked? (safe_path: workspace / p -> resolve() removes .. and links -> is_relative_to(workspace) else ToolError; every tool uses it)
- T3: Why is finish a tool? (silence is ambiguous; finish = explicit, logged stop with a summary; max_steps/budget handle token cost)
- T4: What if a tool hangs? (subprocess.run timeout kills it -> ToolError -> ok=False text with hint; latency_ms only measures, never stops; pure-Python tools are not covered)
- T4: Model error vs our bug? (model: bad name/JSON/types/path -> fix-it hint; bug: unexpected exception -> reported with its type, run survives; wrong results w/o exception are caught by tests/gates)
- T5: Why JSONL? (append one complete line per event: cheap, crash-safe, streamable/greppable/pandas; a big JSON array is invalid after a crash and needs full rewrites; trace is NOT sent to the model)
- T5: What do you check first when a run fails? (how it ended -> first ok:false and its output -> repeated identical calls = loop -> steps/tokens in summary)
- T5: Link to OpenTelemetry? (same model: run = trace, each llm/tool call = span with start, duration, attributes; OTel adds nesting, IDs, GenAI conventions, exporters; swap only Tracer.log)
- T6: Why the same tool_call_id? (several calls per reply: id pairs result with call; API requires exactly one tool message per call id or rejects the next request)
- T6: Why test the loop with a fake model? (repeatable, free, fast, no key -> runs in CI; scripts rare cases: never stops, bad calls, network failure; tests the loop, evals measure the model)
- T7: Why gate instead of trusting the model? (models are confident and wrong; we run pytest OURSELVES after every successful edit, even if the model skips run_tests; live: gate named the still-failing test -> 7-8 steps vs 11)
- T7: What is context engineering? (deciding EVERYTHING in the model's context: system prompt, tool schemas, history, tool outputs; budget caps tool output: window is limited, tokens cost money+latency, noise lowers answer quality)
- T8: Why commit the bug and restore after each run? (a fixed, known starting state makes the demo repeatable: anyone, or the eval, can rerun the exact same task; the agent edits files in place, so git checkout resets it)
- T8: Why can't 1-2 runs prove "gates save X%"? (n=1, models are nondeterministic, tasks differ (1 bug vs 2); need many tasks x several runs, both settings, same model, the eval re-checks tests itself, report average + spread -> T12/T13)
- T9: What if the plan JSON is broken? (Pydantic check fails -> exact error sent back -> ONE retry -> fails again = PlanError -> run ends status=error "Planning failed", no step runs. The plan never goes to dispatch: steps become task text for run())
- T9: Why re-plan only once? (plan->fail->plan->fail can loop forever; 2 failed plans means the problem is likely not the plan (impossible task, broken env); keeps cost bounded. max_steps counts planner calls so cost is capped and plan vs ReAct is a fair comparison)
- T11: What does "stateless" mean in MCP 2026? (server keeps NO per-connection state: no initialize handshake; every request carries version + client capabilities in _meta. Scales because ANY server copy can answer ANY request: no sticky sessions, a restart/crash loses nothing. Not about RAM or cloud)
- T11: Why read-only first, and isError vs protocol error? (least privilege: MCP clients are often LLM-driven and can be tricked by text they read (prompt injection); write_file/edit_file/run_tests change or RUN code, so enable them deliberately. Bad arguments = tool found and ran its checks -> normal result isError:true so the MODEL reads it and retries; blocked/unknown tool = request for something tools/list never offered -> protocol error -32602)
- T12: Why hide solution/, and why must "before" be exit 1? (the agent could read and copy the answer, so the score would measure copying, not fixing; it is the answer key. pytest exit 1 = tests RAN and failed = a real bug; exit 2/4/5 = pytest could not collect or found no tests = the TASK is broken, not the code)
- T12: Why did only 02 and 20 fail WITH the solution? (both fixes swap one character (+ -> -, * -> /) so the file keeps the same SIZE; copytree keeps the old mtime; Python trusts __pycache__ when mtime+size match -> ran the stale buggy .pyc. -B = never write .pyc, so every run compiles the real source)
- T13: Why rerun pytest with the ORIGINAL tests? (the judge is not the gate: the gate runs INSIDE the run and feeds the model; the judge runs AFTER and the model never sees it. finished = the model's claim, and it may have edited a test, so restore originals first, then our exit code is the verdict)
- T13: Why 3 runs per task? (NOT the 3 settings: runs = repeats of the SAME task+setting because the model is nondeterministic; per-run pass rate shows the spread, e.g. 90%/70%/80% = one run is not trustworthy)
- T13: 85% vs 80% over 60 runs, real? (51 vs 48 passes = 3 runs apart, within run-to-run noise; need more tasks/runs or a significance test before claiming it. A 429 is the provider's quota, not the agent's skill, so counting it as a fail corrupts the score)
- T16: Map vs grep "import money"? (grep finds only DIRECT, exactly-spelled imports: misses test_invoice -> invoice -> cart -> money, misses `from app import money` / `import app.money as m` / `from . import money`, and hits comments/strings. The map resolves every form to a real file and follows the chain. `from . import cart` loads ONLY cart from the same package)
- T16: Why ast, not the model? (free, instant, same answer every time, no tokens; the model reading every file costs tokens (we hit the daily limit), is slow, and can miss or invent an import)
- T16: Why TYPE_CHECKING / function imports are not cycles? (a circular import crashes only if BOTH imports run while the files are still loading; TYPE_CHECKING code never runs, function imports run later when called. Task 17's correct fix uses TYPE_CHECKING, so counting it = a false alarm on correct code)
- T17: Why checks as code, not the LLM's opinion? (the model would grade its OWN work; LLMs are confident and wrong, give different verdicts per run, cost tokens. Code: same answer every time, free, instant, unit-tested. Checks run AFTER an edit and their line goes back INTO the loop)
- T17: Tests pass but CHECKS warns out of scope: what now, who decides? (not secrets: it means "you changed a file unconnected to the task". Agent: check if the change was needed (find_dependents), undo it if not, or explain why in finish. Warnings are advice, not a block; a HUMAN reviewer decides, using the trace. The harness only reports)
- T17: Why skip out-of-scope when the task names no file? (no anchor to measure scope from; tasks 15/16/18/20 name no file, so EVERY correct fix would be flagged = false alarms that teach the model to ignore CHECKS or undo good fixes)
- T14: Why a fake model in CI? (no API cost or rate limit, no secret needed in GitHub, and the SAME result every run: a red CI means OUR code broke, not model randomness. Real-model evidence comes from the eval)
