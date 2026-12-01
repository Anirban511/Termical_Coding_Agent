"""MCP server: Forge's tools for other apps, over stdin/stdout. stdout carries protocol messages ONLY."""

from __future__ import annotations

import json
import sys
import tomllib
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import IO, Any, Callable

import forge.tools  # noqa: F401
from forge.dispatch import dispatch
from forge.gates import truncate
from forge.jsonrpc import InvalidParams, Method, RpcError, handle_line
from forge.llm import ToolCall
from forge.registry import REGISTRY, openai_schemas
from forge.tools import Context

PROTOCOL_VERSION = "2026-07-28"
SUPPORTED_VERSIONS = [PROTOCOL_VERSION]
VERSION_KEY = "io.modelcontextprotocol/protocolVersion"
CAPABILITIES_KEY = "io.modelcontextprotocol/clientCapabilities"
SERVER_INFO_KEY = "io.modelcontextprotocol/serverInfo"
SERVER_INFO = {"name": "forge", "version": "0.1.0"}
READ_ONLY = ["read_file", "list_dir", "grep", "find_dependents", "related_tests"]
OUTPUT_BUDGET = 20_000
LIST_TTL_MS = 300_000


class UnsupportedVersion(RpcError):
    """The request asked for a protocol version this server does not speak (-32022)."""

    code = -32022


@dataclass
class ServerConfig:
    """Which tools outside clients may call, and where every call is recorded."""

    allow: list[str]
    audit_path: Path


def load_config(path: Path) -> ServerConfig:
    """Read forge.toml. No file means read-only, so a forgotten config is never a risk."""
    data = tomllib.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    allow = data.get("allow", READ_ONLY)
    unknown = [name for name in allow if name not in REGISTRY]
    if unknown:
        raise ValueError(f"{path}: unknown tools in allow: {unknown}. Known: {sorted(REGISTRY)}")
    return ServerConfig(allow=list(allow), audit_path=Path(data.get("audit_log", "audit.jsonl")))


def build_methods(ctx: Context, cfg: ServerConfig) -> dict[str, Method]:
    """The MCP methods, wired to the same registry and dispatcher the agent uses."""
    allow = set(cfg.allow)

    def discover(params: dict[str, Any]) -> dict[str, Any]:
        return {
            "supportedVersions": SUPPORTED_VERSIONS,
            "capabilities": {"tools": {}},
            "ttlMs": LIST_TTL_MS,
            "cacheScope": "public",
        }

    def tools_list(params: dict[str, Any]) -> dict[str, Any]:
        tools = [
            {"name": f["name"], "description": f["description"], "inputSchema": f["parameters"]}
            for f in (s["function"] for s in openai_schemas(allow))
        ]
        return {"tools": tools}

    def tools_call(params: dict[str, Any]) -> dict[str, Any]:
        name, arguments = params.get("name"), params.get("arguments", {})
        if not isinstance(name, str):
            raise InvalidParams("Invalid params for tools/call: 'name' must be a string")
        if not isinstance(arguments, dict):
            raise InvalidParams("Invalid params for tools/call: 'arguments' must be an object")
        if name not in allow:
            _audit(cfg.audit_path, name, ok=False, latency_ms=0, blocked=True)
            reason = "not allowed by forge.toml" if name in REGISTRY else "no such tool"
            raise InvalidParams(f"Unknown tool: {name} ({reason})")
        result = dispatch(ToolCall(id="mcp", name=name, arguments=json.dumps(arguments)), ctx, allow)
        _audit(cfg.audit_path, name, ok=result.ok, latency_ms=result.latency_ms, blocked=False)
        return {
            "content": [{"type": "text", "text": truncate(result.output, OUTPUT_BUDGET)}],
            "isError": not result.ok,
        }

    return {
        "server/discover": _mcp(discover),
        "tools/list": _mcp(tools_list),
        "tools/call": _mcp(tools_call),
    }


def _mcp(fn: Callable[[dict[str, Any]], dict[str, Any]]) -> Method:
    def method(params: dict[str, Any]) -> dict[str, Any]:
        _check_meta(params)
        return {"resultType": "complete", **fn(params), "_meta": {SERVER_INFO_KEY: SERVER_INFO}}

    return method


def _check_meta(params: dict[str, Any]) -> None:
    meta = params.get("_meta")
    if not (
        isinstance(meta, dict)
        and isinstance(meta.get(VERSION_KEY), str)
        and isinstance(meta.get(CAPABILITIES_KEY), dict)
    ):
        raise InvalidParams(f"params._meta must include {VERSION_KEY} and {CAPABILITIES_KEY}")
    if meta[VERSION_KEY] not in SUPPORTED_VERSIONS:
        raise UnsupportedVersion(
            "Unsupported protocol version",
            {"supported": SUPPORTED_VERSIONS, "requested": meta[VERSION_KEY]},
        )


def _audit(path: Path, tool: str, *, ok: bool, latency_ms: int, blocked: bool) -> None:
    record = {
        "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        "tool": tool,
        "ok": ok,
        "latency_ms": latency_ms,
        "blocked": blocked,
    }
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")


def serve(methods: dict[str, Method], stdin: IO[str], stdout: IO[str]) -> None:
    """Read one message per line, write one reply per line, until stdin closes."""
    for line in stdin:
        if not line.strip():
            continue
        reply = handle_line(line, methods)
        if reply is not None:
            stdout.write(reply + "\n")
            stdout.flush()


def main(workspace: Path, config_path: Path) -> None:
    """Entry point for `forge serve`: UTF-8 pipes, logs to stderr, then serve until EOF."""
    sys.stdin.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")  # type: ignore[union-attr]
    cfg = load_config(config_path)
    ctx = Context(workspace=workspace)
    print(f"forge MCP server: workspace={ctx.workspace} allow={cfg.allow} audit={cfg.audit_path}",
          file=sys.stderr, flush=True)
    serve(build_methods(ctx, cfg), sys.stdin, sys.stdout)
