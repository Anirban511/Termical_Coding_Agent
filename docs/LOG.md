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

## Revise
Interview questions I answered weakly (add them here during the quiz step):
- T2: Why generate the JSON Schema from Pydantic? (one model = schema the model sees AND validation of its args; cannot drift)
- T2: What makes a good tool description? (what it does, when to use, when NOT to vs similar tools, limits/output format)
