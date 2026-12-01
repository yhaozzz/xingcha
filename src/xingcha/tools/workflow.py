"""Workflow orchestration tool.

Runs a named, ordered plan with one subagent per step. Steps are sequential so
later steps can build on earlier reports. Workflow events are written to the
session log and are visible in ``/trace``.
"""

from __future__ import annotations

from .registry import tool


@tool(
    "workflow",
    "Run a named multi-step plan, one subagent per step, and return each "
    "step's report. Steps run sequentially by default; set parallel=true only "
    "when steps are independent. Use `task` for a single independent subtask.",
    {
        "type": "object",
        "properties": {
            "name": {"type": "string", "description": "Short workflow name."},
            "parallel": {
                "type": "boolean",
                "description": "Run independent steps concurrently (non-interactive modes only).",
            },
            "steps": {
                "type": "array",
                "description": "Ordered steps; each becomes one subagent.",
                "items": {
                    "type": "object",
                    "properties": {
                        "title": {
                            "type": "string",
                            "description": "Short step title.",
                        },
                        "prompt": {
                            "type": "string",
                            "description": "Complete, self-contained instructions for this step.",
                        },
                    },
                    "required": ["title", "prompt"],
                },
            },
        },
        "required": ["name", "steps"],
    },
    read_only=True,
)
def workflow(ctx, name: str, steps: list, parallel: bool = False) -> str:
    return ctx.run_workflow(name, steps, parallel=parallel)
