"""T1 smoke test: one real call to the model configured in .env.

Run: uv run python scripts/say_hi.py
"""

import sys

from forge.llm import chat

# Windows consoles default to cp1252, which cannot print emoji the model may send.
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

reply = chat([{"role": "user", "content": "say hi"}], [])
print("reply:", reply.text)
print("tokens in/out:", reply.tokens_in, reply.tokens_out)
