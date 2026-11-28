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

## Revise
Interview questions I answered weakly (add them here during the quiz step):
-
