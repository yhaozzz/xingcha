"""Anthropic-protocol LLM client.

Works with any endpoint that speaks the Anthropic Messages API -- the same
protocol Claude Code uses. The default DeepSeek endpoint
(https://api.deepseek.com/anthropic) is one such compatibility layer.
"""

from __future__ import annotations

from typing import Any, Callable

import anthropic

from ..config import ProviderConfig
from ..errors import LLMError


class LLM:
    def __init__(self, cfg: ProviderConfig):
        self.cfg = cfg
        headers: dict[str, str] = {}
        if cfg.api_key and cfg.auth_scheme in ("auto", "bearer"):
            headers["Authorization"] = f"Bearer {cfg.api_key}"
        self.client = anthropic.Anthropic(
            api_key=cfg.api_key,
            base_url=cfg.base_url or None,
            default_headers=headers or None,
            max_retries=3,
        )
        self.model = cfg.model

    def _kwargs(
        self,
        system: str,
        messages: list[dict],
        tools: list[dict] | None,
        max_tokens: int | None = None,
    ) -> dict[str, Any]:
        kwargs: dict[str, Any] = {
            "model": self.model,
            "max_tokens": max_tokens or self.cfg.max_tokens,
            "system": system,
            "messages": messages,
        }
        if tools:
            kwargs["tools"] = tools
        if self.cfg.temperature is not None:
            kwargs["temperature"] = self.cfg.temperature
        return kwargs

    def stream(
        self,
        system: str,
        messages: list[dict],
        tools: list[dict] | None = None,
        on_text: Callable[[str], None] | None = None,
    ):
        """Send a request and stream text deltas; return the final Message."""
        try:
            with self.client.messages.stream(**self._kwargs(system, messages, tools)) as stream:
                if on_text is not None:
                    for event in stream:
                        delta = getattr(event, "delta", None)
                        if (
                            getattr(event, "type", None) == "content_block_delta"
                            and getattr(delta, "type", None) == "text_delta"
                        ):
                            on_text(delta.text)
                return stream.get_final_message()
        except anthropic.APIError as exc:
            raise LLMError(f"LLM request failed: {exc}") from exc
        except (KeyboardInterrupt, SystemExit):
            raise
        except Exception as exc:  # network / protocol errors from the compat layer
            raise LLMError(f"LLM request failed: {type(exc).__name__}: {exc}") from exc

    def complete(
        self,
        system: str,
        messages: list[dict],
        tools: list[dict] | None = None,
        max_tokens: int | None = None,
    ) -> str:
        """Non-streaming request; returns concatenated text."""
        try:
            response = self.client.messages.create(
                **self._kwargs(system, messages, tools, max_tokens)
            )
        except anthropic.APIError as exc:
            raise LLMError(f"LLM request failed: {exc}") from exc
        except (KeyboardInterrupt, SystemExit):
            raise
        except Exception as exc:
            raise LLMError(f"LLM request failed: {type(exc).__name__}: {exc}") from exc
        return "".join(
            getattr(block, "text", "")
            for block in response.content
            if getattr(block, "type", None) == "text"
        )
