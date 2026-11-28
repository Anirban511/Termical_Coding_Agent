"""T2 demo: register one tool and print the menu the model would see.

Run: uv run python scripts/registry_demo.py
"""

import json

from pydantic import BaseModel, Field

from forge.registry import REGISTRY, openai_schemas, tool


class AddArgs(BaseModel):
    a: int = Field(description="First number")
    b: int = Field(description="Second number")


print("1) Before the decorator runs, REGISTRY =", REGISTRY)


@tool("add", "Add two whole numbers. Do not use for text.", AddArgs)
def add(args: AddArgs, ctx: object) -> str:
    return str(args.a + args.b)


print("2) After @tool, REGISTRY keys =", list(REGISTRY))
print("3) add() still works as a normal function:", add(AddArgs(a=2, b=3), None))

print("4) The menu sent to the model (openai_schemas()):")
print(json.dumps(openai_schemas(), indent=2))

print("5) What the dispatcher (T4) will do with a model request like add({'a': 4, 'b': 5}):")
spec = REGISTRY["add"]  # look the tool up by name
args = spec.args_model.model_validate({"a": 4, "b": 5})  # check the arguments
print("   result:", spec.fn(args, None))  # run it

print("6) Registering 'add' a second time:")
try:
    tool("add", "duplicate", AddArgs)(add)
except ValueError as err:
    print("   ValueError:", err)
