"""Tool registry: the single menu of tools that both the agent loop and the MCP server read.

Why this module exists: the model can only call a tool it has been told about, and the
dispatcher can only run a tool it can look up by name. Keeping both facts in ONE dict means
the menu the model sees and the code that runs can never drift apart.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Callable

from pydantic import BaseModel

if TYPE_CHECKING:  # only for type hints; Context is built in T3 (forge/tools.py)
    from forge.tools import Context

ToolFn = Callable[[BaseModel, "Context"], str]


@dataclass
class ToolSpec:
    """Everything Forge knows about one tool."""

    name: str
    description: str  # tells the model WHEN to use it and when NOT to
    args_model: type[BaseModel]  # validates arguments AND produces the JSON Schema
    fn: ToolFn  # the Python function that does the work


REGISTRY: dict[str, ToolSpec] = {}


def tool(name: str, description: str, args_model: type[BaseModel]) -> Callable[[ToolFn], ToolFn]:
    """Decorator that adds a function to REGISTRY, so defining a tool and listing it is one step.

    Usage:
        @tool("read_file", "Read a text file ...", ReadFileArgs)
        def read_file(args: ReadFileArgs, ctx: Context) -> str: ...

    Rules:
    - Raise ValueError (naming the tool) if `name` is already registered.
    - Return the ORIGINAL function unchanged, so it can still be called directly in tests.
    """

    def register(fn: ToolFn) -> ToolFn:
        if name in REGISTRY:
            raise ValueError(f"Tool {name!r} is already registered")
        REGISTRY[name] = ToolSpec(name=name, description=description, args_model=args_model, fn=fn)
        return fn

    return register


def openai_schemas(allow: set[str] | None = None) -> list[dict[str, Any]]:
    """Build the `tools=` list for `llm.chat`, i.e. the menu the model is shown.

    Each item: {"type": "function", "function": {"name", "description",
    "parameters": args_model.model_json_schema()}}.

    `allow=None` means every tool; otherwise only tools whose name is in `allow`
    (names in `allow` that are not registered are ignored). Keeps registration order.
    """
    schemas: list[dict[str, Any]] = []
    for spec in REGISTRY.values():  # dicts keep insertion order, so this is registration order
        if allow is not None and spec.name not in allow:
            continue
        schemas.append(
            {
                "type": "function",
                "function": {
                    "name": spec.name,
                    "description": spec.description,
                    "parameters": spec.args_model.model_json_schema(),
                },
            }
        )
    return schemas
