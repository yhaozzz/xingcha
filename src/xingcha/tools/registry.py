"""Tool registry, execution policy hooks and argument validation.

A tool is a function ``handler(ctx, **input) -> str`` decorated with
``@tool(name, description, schema, read_only=..., concurrency_safe=...)``.
Handlers receive the running Agent as ``ctx``.

Optional policy hooks:
- pre-execute hooks may return a denial string; denials cannot be reversed.
- post-execute hooks may replace the output by returning a string.

The registry is module-global on purpose: importing a tool module registers its
handlers, so adding a file under ``xingcha/tools/`` and importing it in
``tools/__init__.py`` is all it takes to extend the agent.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from ..errors import ToolError


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    schema: dict
    handler: Callable[..., str]
    read_only: bool = False
    concurrency_safe: bool = False


REGISTRY: dict[str, Tool] = {}

PRE_EXECUTE_HOOKS: list[Callable[..., str | None]] = []
POST_EXECUTE_HOOKS: list[Callable[..., str | None]] = []


def tool(
    name: str,
    description: str,
    schema: dict,
    read_only: bool = False,
    concurrency_safe: bool = False,
):
    """Register a handler as the tool *name*."""

    def register(handler: Callable[..., str]) -> Callable[..., str]:
        if name in REGISTRY:
            raise ValueError(f"duplicate tool name: {name}")
        REGISTRY[name] = Tool(
            name,
            description,
            schema,
            handler,
            read_only=read_only,
            concurrency_safe=concurrency_safe,
        )
        return handler

    return register


def pre_execute_hook(handler: Callable[..., str | None]):
    """Register a policy hook that may deny a call by returning a string."""
    PRE_EXECUTE_HOOKS.append(handler)
    return handler


def post_execute_hook(handler: Callable[..., str | None]):
    """Register a hook that may replace a successful tool result."""
    POST_EXECUTE_HOOKS.append(handler)
    return handler


def get_tool(name: str) -> Tool | None:
    return REGISTRY.get(name)


def schemas(exclude: set[str] | None = None) -> list[dict]:
    """API tool definitions, optionally omitting some tool names."""
    excluded = exclude or set()
    return [
        {
            "name": item.name,
            "description": item.description,
            "input_schema": item.schema,
        }
        for name, item in REGISTRY.items()
        if name not in excluded
    ]


def validate_args(tool: Tool, args: dict) -> None:
    """Lightweight schema check so bad calls fail before side effects."""
    if not isinstance(args, dict):
        raise ToolError("tool arguments must be a JSON object", code="INVALID_ARGS")
    schema = tool.schema if isinstance(tool.schema, dict) else {}
    for key in schema.get("required", []) or []:
        if key not in args:
            raise ToolError(
                f"missing required argument '{key}'", code="INVALID_ARGS"
            )
    properties = schema.get("properties") or {}
    checks: dict[str, type] = {
        "string": str,
        "array": list,
        "object": dict,
        "boolean": bool,
        "number": (int, float),
    }
    for key, value in args.items():
        spec = properties.get(key)
        if not isinstance(spec, dict):
            continue
        expected = spec.get("type")
        if expected == "integer":
            if isinstance(value, bool) or not isinstance(value, int):
                raise ToolError(
                    f"argument '{key}' must be an integer", code="INVALID_ARGS"
                )
            continue
        python_type = checks.get(expected)
        if python_type is None:
            continue
        if not isinstance(value, python_type):
            raise ToolError(
                f"argument '{key}' must be {expected}", code="INVALID_ARGS"
            )
