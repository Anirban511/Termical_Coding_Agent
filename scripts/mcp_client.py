"""A tiny MCP client: starts `forge serve`, sends a few requests, prints the replies.

Run from the project root:  uv run python scripts/mcp_client.py
"""

import json
import subprocess
import sys
from typing import Any

META = {
    "io.modelcontextprotocol/protocolVersion": "2026-07-28",
    "io.modelcontextprotocol/clientCapabilities": {},
    "io.modelcontextprotocol/clientInfo": {"name": "forge-demo-client", "version": "0.1.0"},
}


def request(proc: subprocess.Popen[str], id_: int, method: str, params: dict[str, Any]) -> dict[str, Any]:
    msg = {"jsonrpc": "2.0", "id": id_, "method": method, "params": {**params, "_meta": META}}
    assert proc.stdin is not None and proc.stdout is not None
    proc.stdin.write(json.dumps(msg) + "\n")
    proc.stdin.flush()
    return json.loads(proc.stdout.readline())


def show(title: str, reply: dict[str, Any]) -> None:
    print(f"\n=== {title}")
    print(json.dumps(reply, indent=2)[:1200])


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    proc = subprocess.Popen(
        [sys.executable, "-m", "forge.cli", "serve", "--workspace", "examples/toy_bug"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
        encoding="utf-8",
    )
    try:
        show("server/discover", request(proc, 1, "server/discover", {}))
        tools = request(proc, 2, "tools/list", {})
        print("\n=== tools/list ->", [t["name"] for t in tools["result"]["tools"]])
        show("tools/call read_file", request(proc, 3, "tools/call", {"name": "read_file", "arguments": {"path": "calc.py"}}))
        show("tools/call write_file (blocked)", request(
            proc, 4, "tools/call", {"name": "write_file", "arguments": {"path": "x.txt", "content": "hi"}}
        ))
        show("tools/call read_file outside the workspace", request(
            proc, 5, "tools/call", {"name": "read_file", "arguments": {"path": "../../forge.toml"}}
        ))
    finally:
        assert proc.stdin is not None
        proc.stdin.close()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
    print(f"\nserver exited with code {proc.returncode}")


if __name__ == "__main__":
    main()
