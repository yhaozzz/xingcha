"""Built-in tools.

Public API: :data:`REGISTRY`, :func:`schemas`, :func:`get_tool` and the
``@tool`` decorator. Importing this package registers every built-in tool.
To add a tool, create a module here that uses ``from .registry import tool``
and import it in the list below.
"""

from __future__ import annotations

from .registry import REGISTRY, Tool, get_tool, schemas, tool  # noqa: F401

# Importing tool modules registers their handlers. Order defines tool order.
from . import files, search, shell, subagent, todo, web  # noqa: E402,F401
