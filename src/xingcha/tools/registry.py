"""Tool registry.

A tool is a function ``handler(ctx, **input) -> str`` decorated with
``@tool(name, description, schema, read_only=...)``. Handlers receive the
running Agent as ``ctx`` (cwd, config, ui, session, llm, depth,
spawn_subagent).

The registry is module-global on purpose: importing a tool module registers its
handlers, so adding a file under ``xingcha/tools/`` and importing it in
``tools/__init__.py`` is all it takes to extend the agent.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    schema: dict
    handler: Callable[..., str]
    read_only: bool = False


REGISTRY: dict[str, Tool] = {}


def tool(
    name: str,
    description: str,
    schema: dict,
    read_only: bool = False,
):
    """Register a handler as the tool *name*."""

    def register(handler: Callable[..., str]) -> Callable[..., str]:
        if name in REGISTRY:
            raise ValueError(f"duplicate tool name: {name}")
        REGISTRY[name] = Tool(name, description, schema, handler, read_only)
        return handler

    return register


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
