"""Exception types shared across xingcha."""

from __future__ import annotations


class XingchaError(RuntimeError):
    """Base class for expected, user-facing failures."""


class ConfigError(XingchaError):
    """Invalid or missing configuration."""


class LLMError(XingchaError):
    """The model endpoint failed or returned an error."""


class ToolError(XingchaError):
    """A tool refused or failed to execute."""

    def __init__(self, message: str, *, code: str = "TOOL_ERROR"):
        super().__init__(message)
        self.code = code


class Cancelled(XingchaError):
    """The current run was cancelled by the user."""
