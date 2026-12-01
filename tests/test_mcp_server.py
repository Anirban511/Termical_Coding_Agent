"""Tests for forge.mcp_server: MCP shapes, governance (allowlist + audit), and a real stdio process."""

import io
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from forge.jsonrpc import handle_line
from forge.mcp_server import ServerConfig, build_methods, load_config, serve
from forge.tools import Context

META = {
    "io.modelcontextprotocol/protocolVersion": "2026-07-28",
    "io.modelcontextprotocol/clientCapabilities": {},
}


@pytest.fixture
def ws(tmp_path: Path) -> Path:
    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / "calc.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    return workspace


@pytest.fixture
def audit(tmp_path: Path) -> Path:
    return tmp_path / "audit.jsonl"


@pytest.fixture
def methods(ws: Path, audit: Path) -> dict[str, Any]:
    return build_methods(Context(workspace=ws), ServerConfig(allow=["read_file", "list_dir", "grep"], audit_path=audit))


def call(methods: dict[str, Any], method: str, params: dict[str, Any] | None = None, meta: Any = META) -> dict[str, Any]:
    p = dict(params or {})
    if meta is not None:
        p["_meta"] = meta
    reply = handle_line(json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": p}), methods)
    assert reply is not None
    return json.loads(reply)


def audit_lines(audit: Path) -> list[dict[str, Any]]:
    return [json.loads(x) for x in audit.read_text(encoding="utf-8").splitlines()]


def test_discover_shape(methods: dict[str, Any]) -> None:
    r = call(methods, "server/discover")["result"]
    assert r["resultType"] == "complete"
    assert r["supportedVersions"] == ["2026-07-28"]
    assert r["capabilities"] == {"tools": {}}
    assert isinstance(r["ttlMs"], int) and r["cacheScope"] == "public"
    assert r["_meta"]["io.modelcontextprotocol/serverInfo"]["name"] == "forge"


def test_tools_list_shows_only_allowed_tools(methods: dict[str, Any]) -> None:
    tools = call(methods, "tools/list")["result"]["tools"]
    assert [t["name"] for t in tools] == ["read_file", "list_dir", "grep"]
    assert tools[0]["inputSchema"]["type"] == "object" and "path" in tools[0]["inputSchema"]["properties"]


def test_tools_call_runs_the_tool_and_audits_it(methods: dict[str, Any], audit: Path) -> None:
    r = call(methods, "tools/call", {"name": "read_file", "arguments": {"path": "calc.py"}})["result"]
    assert r["isError"] is False and r["resultType"] == "complete"
    assert r["content"][0]["type"] == "text" and "2|     return a + b" in r["content"][0]["text"]
    [line] = audit_lines(audit)
    assert (line["tool"], line["ok"], line["blocked"]) == ("read_file", True, False)
    assert {"ts", "latency_ms"} <= line.keys()


def test_blocked_tool_is_a_protocol_error_and_audited(methods: dict[str, Any], ws: Path, audit: Path) -> None:
    err = call(methods, "tools/call", {"name": "write_file", "arguments": {"path": "x.txt", "content": "hi"}})["error"]
    assert err["code"] == -32602 and "not allowed by forge.toml" in err["message"]
    assert not (ws / "x.txt").exists()
    last = audit_lines(audit)[-1]
    assert (last["tool"], last["ok"], last["blocked"]) == ("write_file", False, True)


def test_unknown_tool_is_a_protocol_error(methods: dict[str, Any]) -> None:
    err = call(methods, "tools/call", {"name": "rm_rf", "arguments": {}})["error"]
    assert err["code"] == -32602 and "no such tool" in err["message"]


def test_bad_arguments_are_a_tool_error_not_a_protocol_error(methods: dict[str, Any]) -> None:
    r = call(methods, "tools/call", {"name": "read_file", "arguments": {}})["result"]
    assert r["isError"] is True and "bad arguments" in r["content"][0]["text"]


def test_sandbox_still_applies_over_mcp(methods: dict[str, Any]) -> None:
    r = call(methods, "tools/call", {"name": "read_file", "arguments": {"path": "../../secret.txt"}})["result"]
    assert r["isError"] is True and "outside the workspace" in r["content"][0]["text"]


def test_arguments_must_be_an_object(methods: dict[str, Any]) -> None:
    assert call(methods, "tools/call", {"name": "read_file", "arguments": "calc.py"})["error"]["code"] == -32602


@pytest.mark.parametrize("meta", [None, {}, {"io.modelcontextprotocol/protocolVersion": "2026-07-28"}])
def test_missing_meta_is_invalid_params(methods: dict[str, Any], meta: Any) -> None:
    assert call(methods, "tools/list", meta=meta)["error"]["code"] == -32602


def test_unsupported_version_lists_what_we_support(methods: dict[str, Any]) -> None:
    meta = {**META, "io.modelcontextprotocol/protocolVersion": "1900-01-01"}
    err = call(methods, "tools/list", meta=meta)["error"]
    assert err["code"] == -32022
    assert err["data"] == {"supported": ["2026-07-28"], "requested": "1900-01-01"}


def test_config_defaults_to_read_only(tmp_path: Path) -> None:
    cfg = load_config(tmp_path / "missing.toml")
    assert cfg.allow == ["read_file", "list_dir", "grep", "find_dependents", "related_tests"]


def test_config_with_unknown_tool_fails_loudly(tmp_path: Path) -> None:
    path = tmp_path / "forge.toml"
    path.write_text('allow = ["read_file", "launch_rockets"]\n', encoding="utf-8")
    with pytest.raises(ValueError, match="launch_rockets"):
        load_config(path)


def test_serve_loop_one_reply_line_per_request(methods: dict[str, Any]) -> None:
    lines = [
        json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {"_meta": META}}),
        "",
        json.dumps({"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {}}),
        "not json",
    ]
    out = io.StringIO()
    serve(methods, io.StringIO("\n".join(lines) + "\n"), out)
    replies = [json.loads(x) for x in out.getvalue().splitlines()]
    assert [r.get("id") for r in replies] == [1, None]
    assert replies[1]["error"]["code"] == -32700


def test_real_process_stdout_is_protocol_only(ws: Path, tmp_path: Path) -> None:
    config = tmp_path / "forge.toml"
    config.write_text(f'allow = ["read_file"]\naudit_log = {json.dumps(str(tmp_path / "a.jsonl"))}\n', encoding="utf-8")
    msg = {"jsonrpc": "2.0", "id": 7, "method": "tools/call",
           "params": {"name": "read_file", "arguments": {"path": "calc.py"}, "_meta": META}}
    done = subprocess.run(
        [sys.executable, "-m", "forge.cli", "serve", "--workspace", str(ws), "--config", str(config)],
        input=json.dumps(msg) + "\n", capture_output=True, text=True, encoding="utf-8", timeout=30,
    )
    assert done.returncode == 0
    [line] = done.stdout.splitlines()
    assert json.loads(line)["result"]["isError"] is False
    assert "forge MCP server" in done.stderr
