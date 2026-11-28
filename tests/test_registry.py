"""Tests for forge.registry. Each test starts with an empty registry and the real one is restored after."""

from collections.abc import Iterator

import pytest
from pydantic import BaseModel, Field

from forge import registry
from forge.registry import REGISTRY, ToolSpec, openai_schemas, tool


@pytest.fixture(autouse=True)
def empty_registry() -> Iterator[None]:
    """REGISTRY is global, so isolate every test: save it, empty it, put it back."""
    saved = dict(REGISTRY)
    REGISTRY.clear()
    yield
    REGISTRY.clear()
    REGISTRY.update(saved)


class EchoArgs(BaseModel):
    text: str = Field(description="What to echo back")
    times: int = 1


def register_echo(name: str = "echo") -> None:
    @tool(name, "Echo text back. Use only in tests.", EchoArgs)
    def echo(args: EchoArgs, ctx: object) -> str:
        return args.text * args.times


# ---------- normal cases ----------

def test_registered_tool_is_stored_as_a_toolspec() -> None:
    register_echo()
    spec = REGISTRY["echo"]
    assert isinstance(spec, ToolSpec)
    assert spec.name == "echo"
    assert spec.args_model is EchoArgs
    assert spec.description == "Echo text back. Use only in tests."


def test_decorator_returns_the_original_function() -> None:
    def shout(args: EchoArgs, ctx: object) -> str:
        return args.text.upper()

    returned = tool("shout", "Shout text.", EchoArgs)(shout)
    assert returned is shout
    assert REGISTRY["shout"].fn is shout
    assert returned(EchoArgs(text="hi"), None) == "HI"


def test_openai_schema_has_the_exact_shape_the_api_expects() -> None:
    register_echo()
    assert openai_schemas() == [
        {
            "type": "function",
            "function": {
                "name": "echo",
                "description": "Echo text back. Use only in tests.",
                "parameters": EchoArgs.model_json_schema(),
            },
        }
    ]
    params = openai_schemas()[0]["function"]["parameters"]
    assert params["required"] == ["text"]  # `times` has a default, so it is optional
    assert params["properties"]["times"]["type"] == "integer"


# ---------- bad input ----------

def test_duplicate_name_raises_and_keeps_the_first_tool() -> None:
    register_echo()
    first_fn = REGISTRY["echo"].fn
    with pytest.raises(ValueError, match="echo"):
        register_echo()
    assert REGISTRY["echo"].fn is first_fn
    assert len(REGISTRY) == 1


# ---------- limits: the allowlist ----------

def test_allow_filters_tools_and_keeps_registration_order() -> None:
    for name in ("a", "b", "c"):
        register_echo(name)
    names = lambda schemas: [s["function"]["name"] for s in schemas]  # noqa: E731
    assert names(openai_schemas()) == ["a", "b", "c"]
    assert names(openai_schemas(allow={"c", "a"})) == ["a", "c"]
    assert names(openai_schemas(allow={"a", "not_registered"})) == ["a"]
    assert openai_schemas(allow=set()) == []


def test_empty_registry_gives_empty_menu() -> None:
    assert openai_schemas() == []
    assert registry.REGISTRY is REGISTRY  # module-level dict, not a copy
