"""JSON-RPC 2.0: one request line in, one reply line out, with no I/O so it is easy to test."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from pydantic import ValidationError

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603

Method = Callable[[dict[str, Any]], dict[str, Any]]


class RpcError(Exception):
    """Raised by a method to send a specific JSON-RPC error code back to the client."""

    code = INTERNAL_ERROR

    def __init__(self, message: str, data: Any = None) -> None:
        super().__init__(message)
        self.message = message
        self.data = data


class InvalidParams(RpcError):
    """Raised by a method when its params are wrong, so the client gets -32602."""

    code = INVALID_PARAMS


def handle_line(line: str, methods: dict[str, Method]) -> str | None:
    """Handle one message; return the reply line, or None for a notification."""
    try:
        msg = json.loads(line)
    except json.JSONDecodeError as err:
        return _error(None, PARSE_ERROR, "Parse error", str(err))

    problem = _check(msg)
    if problem:
        req_id = msg.get("id") if isinstance(msg, dict) and _valid_id(msg.get("id")) else None
        return _error(req_id, INVALID_REQUEST, "Invalid Request", problem)

    req_id = msg.get("id")
    method = methods.get(msg["method"])
    if method is None:
        reply = _error(req_id, METHOD_NOT_FOUND, "Method not found", msg["method"])
    else:
        try:
            params = msg.get("params", {})
            if not isinstance(params, dict):
                raise InvalidParams("params must be an object with named fields")
            reply = _dump({"jsonrpc": "2.0", "id": req_id, "result": method(params)})
        except RpcError as err:
            reply = _error(req_id, err.code, err.message, err.data)
        except ValidationError as err:
            reply = _error(req_id, INVALID_PARAMS, "Invalid params", str(err))
        except Exception as err:
            reply = _error(req_id, INTERNAL_ERROR, "Internal error", f"{type(err).__name__}: {err}")
    return None if "id" not in msg else reply


def _check(msg: Any) -> str:
    if not isinstance(msg, dict):
        return "a request must be a JSON object"
    if msg.get("jsonrpc") != "2.0":
        return 'jsonrpc must be "2.0"'
    if not isinstance(msg.get("method"), str):
        return "method must be a string"
    if "id" in msg and not _valid_id(msg["id"]):
        return "id must be a string, an integer or null"
    if "params" in msg and not isinstance(msg["params"], (dict, list)):
        return "params must be an object or an array"
    return ""


def _valid_id(value: Any) -> bool:
    return value is None or isinstance(value, str) or (isinstance(value, int) and not isinstance(value, bool))


def _error(req_id: Any, code: int, message: str, data: Any = None) -> str:
    error: dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        error["data"] = data
    return _dump({"jsonrpc": "2.0", "id": req_id, "error": error})


def _dump(obj: dict[str, Any]) -> str:
    return json.dumps(obj, separators=(",", ":"))
