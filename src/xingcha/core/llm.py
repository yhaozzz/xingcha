"""LLM client facade.

Two protocols are supported, selected by ``provider.protocol``:

- ``anthropic`` (default): the Anthropic Messages API, including DeepSeek's
  ``/anthropic`` compatibility endpoint.
- ``openai``: OpenAI-compatible Chat Completions (DeepSeek, vLLM, Ollama,
  OpenAI, and other gateways).
"""

from __future__ import annotations

from typing import Any, Callable

import anthropic

from ..config import ProviderConfig
from ..errors import Cancelled, LLMError  # re-exported for compatibility


class _AnthropicLLM:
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
            with self.client.messages.stream(
                **self._kwargs(system, messages, tools)
            ) as stream:
                if on_text is not None:
                    for event in stream:
                        delta = getattr(event, "delta", None)
                        if (
                            getattr(event, "type", None) == "content_block_delta"
                            and getattr(delta, "type", None) == "text_delta"
                        ):
                            on_text(delta.text)
                return stream.get_final_message()
        except Cancelled:
            raise
        except anthropic.APIError as exc:
            raise LLMError(f"LLM request failed: {exc}") from exc
        except (KeyboardInterrupt, SystemExit):
            raise
        except Exception as exc:
            raise LLMError(
                f"LLM request failed: {type(exc).__name__}: {exc}"
            ) from exc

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
        except Cancelled:
            raise
        except anthropic.APIError as exc:
            raise LLMError(f"LLM request failed: {exc}") from exc
        except (KeyboardInterrupt, SystemExit):
            raise
        except Exception as exc:
            raise LLMError(
                f"LLM request failed: {type(exc).__name__}: {exc}"
            ) from exc
        return "".join(
            getattr(block, "text", "")
            for block in response.content
            if getattr(block, "type", None) == "text"
        )


class LLM:
    """Facade that selects the backend from ``provider.protocol``."""

    def __init__(self, cfg: ProviderConfig):
        self.cfg = cfg
        self.model = cfg.model
        if cfg.protocol == "openai":
            from .openai_llm import OpenAICompatibleLLM

            self._impl = OpenAICompatibleLLM(cfg)
        else:
            self._impl = _AnthropicLLM(cfg)

    def stream(
        self,
        system: str,
        messages: list[dict],
        tools: list[dict] | None = None,
        on_text: Callable[[str], None] | None = None,
    ):
        return self._impl.stream(system, messages, tools, on_text)

    def complete(
        self,
        system: str,
        messages: list[dict],
        tools: list[dict] | None = None,
        max_tokens: int | None = None,
    ) -> str:
        return self._impl.complete(system, messages, tools, max_tokens)
