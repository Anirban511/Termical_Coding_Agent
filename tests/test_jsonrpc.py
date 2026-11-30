"""Tests for forge.jsonrpc: every reply is one JSON line, every error has the right code."""

import json
from typing import Any

import pytest
from pydantic import BaseModel

from forge.jsonrpc import InvalidParams, handle_line

calls: list[dict[str, Any]] = []


class AddParams(BaseModel):
    a: int
    b: int


def add(params: dict[str, Any]) -> dict[str, Any]:
    p = AddParams.model_validate(params)
    return {"sum": p.a + p.b}


def record(params: dict[str, Any]) -> dict[str, Any]:
    calls.append(params)
    return {}


def picky(params: dict[str, Any]) -> dict[str, Any]:
    raise InvalidParams("need a name")


def broken(params: dict[str, Any]) -> dict[str, Any]:
    raise ZeroDivisionError("oops")


def multiline(params: dict[str, Any]) -> dict[str, Any]:
    return {"text": "line one\nline two line three"}


def unserializable(params: dict[str, Any]) -> dict[str, Any]:
    return {"value": object()}


METHODS = {"add": add, "record": record, "picky": picky, "broken": broken,
           "multiline": multiline, "unserializable": unserializable}


def send(msg: Any) -> dict[str, Any]:
    line = msg if isinstance(msg, str) else json.dumps(msg)
    reply = handle_line(line, METHODS)
    assert reply is not None
    assert "\n" not in reply and "\r" not in reply
    data = json.loads(reply)
    assert data["jsonrpc"] == "2.0"
    return data


def req(method: str, params: Any = None, id_: Any = 1) -> dict[str, Any]:
    msg: dict[str, Any] = {"jsonrpc": "2.0", "id": id_, "method": method}
    if params is not None:
        msg["params"] = params
    return msg


def test_good_call_returns_result_with_same_id() -> None:
    assert send(req("add", {"a": 2, "b": 3}, id_="abc")) == {"jsonrpc": "2.0", "id": "abc", "result": {"sum": 5}}


def test_parse_error() -> None:
    data = send('{"jsonrpc": "2.0", "method": ')
    assert (data["id"], data["error"]["code"]) == (None, -32700)


@pytest.mark.parametrize(
    "msg",
    [
        [1, 2],
        {"jsonrpc": "1.0", "id": 1, "method": "add"},
        {"jsonrpc": "2.0", "id": 1, "method": 5},
        {"jsonrpc": "2.0", "id": True, "method": "add"},
        {"jsonrpc": "2.0", "id": 1, "method": "add", "params": "a,b"},
    ],
)
def test_invalid_request(msg: Any) -> None:
    assert send(msg)["error"]["code"] == -32600


def test_invalid_request_keeps_a_valid_id() -> None:
    assert send({"jsonrpc": "1.0", "id": 7, "method": "add"})["id"] == 7


def test_method_not_found() -> None:
    data = send(req("delete_everything"))
    assert (data["id"], data["error"]["code"], data["error"]["data"]) == (1, -32601, "delete_everything")


@pytest.mark.parametrize("msg", [req("add", {"a": "x", "b": 3}), req("add", [2, 3]), req("picky", {})])
def test_invalid_params(msg: dict[str, Any]) -> None:
    assert send(msg)["error"]["code"] == -32602


@pytest.mark.parametrize("method", ["broken", "unserializable"])
def test_our_bug_is_internal_error(method: str) -> None:
    data = send(req(method))
    assert data["error"]["code"] == -32603
    assert "result" not in data


def test_notification_runs_but_gets_no_reply() -> None:
    calls.clear()
    assert handle_line(json.dumps({"jsonrpc": "2.0", "method": "record", "params": {"x": 1}}), METHODS) is None
    assert calls == [{"x": 1}]


def test_failing_notification_still_gets_no_reply() -> None:
    assert handle_line(json.dumps({"jsonrpc": "2.0", "method": "nope"}), METHODS) is None
    assert handle_line(json.dumps({"jsonrpc": "2.0", "method": "broken"}), METHODS) is None


def test_newlines_in_results_never_break_the_line() -> None:
    assert send(req("multiline"))["result"]["text"] == "line one\nline two line three"
    reply = handle_line(json.dumps(req("multiline")), METHODS)
    assert reply is not None and len(reply.splitlines()) == 1
