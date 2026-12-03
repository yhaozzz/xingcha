"""OpenAI-compatible Chat Completions client.

Speaks the ``/chat/completions`` protocol used by OpenAI, DeepSeek, vLLM,
Ollama and similar gateways. Converts our Anthropic-style message history and
tool schemas on the way in, and rebuilds Anthropic-style content blocks and a
usage object on the way out so the rest of the agent is protocol-agnostic.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any, Callable

import httpx

from ..config import ProviderConfig
from ..errors import Cancelled, LLMError


def _content_text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                parts.append(str(block.get("text", "")))
        return "\n".join(parts)
    return str(content)


def to_openai_messages(system: str, messages: list[dict]) -> list[dict]:
    """Convert Anthropic-style messages to OpenAI chat messages."""
    out: list[dict] = [{"role": "system", "content": system}]
    for message in messages:
        role = message.get("role")
        content = message.get("content")
        if role == "user":
            if isinstance(content, str):
                out.append({"role": "user", "content": content})
                continue
            tool_results = []
            texts = []
            for block in content or []:
                if not isinstance(block, dict):
                    continue
                kind = block.get("type")
                if kind == "tool_result":
                    tool_results.append(block)
                elif kind == "text":
                    texts.append(str(block.get("text", "")))
            for block in tool_results:
                out.append(
                    {
                        "role": "tool",
                        "tool_call_id": block.get("tool_use_id", ""),
                        "content": _content_text(block.get("content", "")),
                    }
                )
            if texts:
                out.append({"role": "user", "content": "\n".join(texts)})
            elif not tool_results:
                out.append(
                    {
                        "role": "user",
                        "content": json.dumps(content, ensure_ascii=False),
                    }
                )
        elif role == "assistant":
            if isinstance(content, str):
                out.append({"role": "assistant", "content": content})
                continue
            texts = []
            tool_calls = []
            for block in content or []:
                if not isinstance(block, dict):
                    continue
                kind = block.get("type")
                if kind == "text":
                    texts.append(str(block.get("text", "")))
                elif kind == "tool_use":
                    tool_calls.append(
                        {
                            "id": block.get("id", ""),
                            "type": "function",
                            "function": {
                                "name": block.get("name", ""),
                                "arguments": json.dumps(
                                    block.get("input") or {},
                                    ensure_ascii=False,
                                ),
                            },
                        }
                    )
            message_out: dict[str, Any] = {
                "role": "assistant",
                "content": "".join(texts) or None,
            }
            if tool_calls:
                message_out["tool_calls"] = tool_calls
            out.append(message_out)
    return out


def to_openai_tools(tools: list[dict] | None) -> list[dict] | None:
    if not tools:
        return None
    converted = []
    for item in tools:
        converted.append(
            {
                "type": "function",
                "function": {
                    "name": item.get("name", ""),
                    "description": item.get("description", ""),
                    "parameters": item.get("input_schema")
                    or {"type": "object", "properties": {}},
                },
            }
        )
    return converted or None


class OpenAICompatibleLLM:
    def __init__(
        self,
        cfg: ProviderConfig,
        transport: httpx.BaseTransport | None = None,
    ):
        self.cfg = cfg
        self.model = cfg.model
        self.url = (cfg.base_url or "").rstrip("/") + "/chat/completions"
        self._transport = transport

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.cfg.api_key}",
            "Content-Type": "application/json",
        }

    def _payload(
        self,
        system: str,
        messages: list[dict],
        tools: list[dict] | None,
        *,
        stream: bool,
        max_tokens: int | None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": to_openai_messages(system, messages),
            "max_tokens": max_tokens or self.cfg.max_tokens,
            "stream": stream,
        }
        converted_tools = to_openai_tools(tools)
        if converted_tools:
            payload["tools"] = converted_tools
        if self.cfg.temperature is not None:
            payload["temperature"] = self.cfg.temperature
        if stream:
            payload["stream_options"] = {"include_usage": True}
        return payload

    def _client(self) -> httpx.Client:
        kwargs: dict[str, Any] = {"timeout": 600.0}
        if self._transport is not None:
            kwargs["transport"] = self._transport
        return httpx.Client(**kwargs)

    def stream(
        self,
        system: str,
        messages: list[dict],
        tools: list[dict] | None = None,
        on_text: Callable[[str], None] | None = None,
    ):
        text_parts: list[str] = []
        calls: dict[int, dict] = {}
        usage: dict = {}
        try:
            with self._client() as client:
                with client.stream(
                    "POST",
                    self.url,
                    headers=self._headers(),
                    json=self._payload(
                        system, messages, tools, stream=True, max_tokens=None
                    ),
                ) as response:
                    if response.status_code >= 400:
                        body = response.read().decode("utf-8", errors="replace")[:500]
                        raise LLMError(
                            f"LLM request failed: HTTP {response.status_code}: {body}"
                        )
                    for line in response.iter_lines():
                        if not line or not line.startswith("data:"):
                            continue
                        data = line[5:].strip()
                        if data == "[DONE]":
                            break
                        try:
                            chunk = json.loads(data)
                        except json.JSONDecodeError:
                            continue
                        if chunk.get("usage"):
                            usage = chunk["usage"]
                        for choice in chunk.get("choices") or []:
                            delta = choice.get("delta") or {}
                            piece = delta.get("content")
                            if piece:
                                text_parts.append(piece)
                                if on_text is not None:
                                    on_text(piece)
                            for call in delta.get("tool_calls") or []:
                                index = int(call.get("index", 0))
                                entry = calls.setdefault(
                                    index, {"id": "", "name": "", "arguments": ""}
                                )
                                if call.get("id"):
                                    entry["id"] = call["id"]
                                function = call.get("function") or {}
                                if function.get("name"):
                                    entry["name"] = function["name"]
                                if function.get("arguments"):
                                    entry["arguments"] += function["arguments"]
        except LLMError:
            raise
        except Cancelled:
            raise
        except (KeyboardInterrupt, SystemExit):
            raise
        except httpx.HTTPError as exc:
            raise LLMError(
                f"LLM request failed: {type(exc).__name__}: {exc}"
            ) from exc
        except Exception as exc:
            raise LLMError(
                f"LLM request failed: {type(exc).__name__}: {exc}"
            ) from exc

        blocks: list[Any] = []
        if text_parts:
            blocks.append(
                SimpleNamespace(type="text", text="".join(text_parts))
            )
        for index in sorted(calls):
            entry = calls[index]
            if not entry["name"]:
                continue
            try:
                arguments = json.loads(entry["arguments"] or "{}")
            except json.JSONDecodeError:
                arguments = {}
            blocks.append(
                SimpleNamespace(
                    type="tool_use",
                    id=entry["id"] or f"call_{index}",
                    name=entry["name"],
                    input=arguments,
                )
            )
        if not blocks:
            blocks.append(SimpleNamespace(type="text", text=""))
        return SimpleNamespace(content=blocks, usage=self._usage(usage))

    def complete(
        self,
        system: str,
        messages: list[dict],
        tools: list[dict] | None = None,
        max_tokens: int | None = None,
    ) -> str:
        try:
            with self._client() as client:
                response = client.post(
                    self.url,
                    headers=self._headers(),
                    json=self._payload(
                        system,
                        messages,
                        tools,
                        stream=False,
                        max_tokens=max_tokens,
                    ),
                )
                if response.status_code >= 400:
                    raise LLMError(
                        "LLM request failed: HTTP "
                        f"{response.status_code}: {response.text[:500]}"
                    )
                data = response.json()
        except LLMError:
            raise
        except Cancelled:
            raise
        except (KeyboardInterrupt, SystemExit):
            raise
        except httpx.HTTPError as exc:
            raise LLMError(
                f"LLM request failed: {type(exc).__name__}: {exc}"
            ) from exc
        except Exception as exc:
            raise LLMError(
                f"LLM request failed: {type(exc).__name__}: {exc}"
            ) from exc
        choices = data.get("choices") or []
        if not choices:
            return ""
        message = choices[0].get("message") or {}
        return str(message.get("content") or "")

    @staticmethod
    def _usage(usage: dict):
        details = usage.get("prompt_tokens_details") or {}
        return SimpleNamespace(
            input_tokens=int(usage.get("prompt_tokens") or 0),
            output_tokens=int(usage.get("completion_tokens") or 0),
            cache_read_input_tokens=int(details.get("cached_tokens") or 0),
            cache_creation_input_tokens=0,
        )
