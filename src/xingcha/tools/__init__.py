"""Built-in tools.

Public API: :data:`REGISTRY`, :func:`schemas`, :func:`get_tool`, the ``@tool``
decorator, policy hooks and :func:`validate_args`. Importing this package
registers every built-in tool. To add a tool, create a module here that uses
``from .registry import tool`` and import it in the list below.
"""

from __future__ import annotations

from .registry import (  # noqa: F401
    POST_EXECUTE_HOOKS,
    PRE_EXECUTE_HOOKS,
    REGISTRY,
    Tool,
    get_tool,
    post_execute_hook,
    pre_execute_hook,
    schemas,
    tool,
    validate_args,
)

# Importing tool modules registers their handlers. Order defines tool order.
from . import (  # noqa: E402,F401
    board,
    files,
    guards,
    search,
    shell,
    skills,
    subagent,
    todo,
    web,
    workflow,
)
