from __future__ import annotations

import json

import httpx

from xingcha.config import ProviderConfig
from xingcha.core.llm import LLM
from xingcha.core.openai_llm import (
    OpenAICompatibleLLM,
    to_openai_messages,
    to_openai_tools,
)


def _config(**overrides):
    values = {
        "base_url": "http://test/v1",
        "api_key": "sk-test",
        "model": "test-model",
        "max_tokens": 512,
        "temperature": None,
        "auth_scheme": "auto",
        "protocol": "openai",
    }
    values.update(overrides)
    return ProviderConfig(**values)


def test_message_conversion():
    messages = [
        {"role": "user", "content": "hello"},
        {
            "role": "assistant",
            "content": [
                {"type": "text", "text": "let me look"},
                {
                    "type": "tool_use",
                    "id": "t1",
                    "name": "read_file",
                    "input": {"path": "a.txt"},
                },
            ],
        },
        {
            "role": "user",
            "content": [
                {"type": "tool_result", "tool_use_id": "t1", "content": "data"}
            ],
        },
    ]

    converted = to_openai_messages("sys", messages)
    assert converted[0] == {"role": "system", "content": "sys"}
    assert converted[1] == {"role": "user", "content": "hello"}
    assert converted[2]["role"] == "assistant"
    assert converted[2]["content"] == "let me look"
    call = converted[2]["tool_calls"][0]
    assert call["id"] == "t1"
    assert call["function"]["name"] == "read_file"
    assert json.loads(call["function"]["arguments"]) == {"path": "a.txt"}
    assert converted[3] == {
        "role": "tool",
        "tool_call_id": "t1",
        "content": "data",
    }


def test_tool_conversion():
    tools = [
        {
            "name": "read_file",
            "description": "Read a file",
            "input_schema": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
        }
    ]
    converted = to_openai_tools(tools)
    assert converted[0]["type"] == "function"
    assert converted[0]["function"]["name"] == "read_file"
    assert converted[0]["function"]["parameters"]["required"] == ["path"]
    assert to_openai_tools(None) is None


def test_facade_selects_openai_backend():
    llm = LLM(_config())
    assert isinstance(llm._impl, OpenAICompatibleLLM)


def test_stream_parses_text_tools_and_usage():
    chunks = [
        {"choices": [{"delta": {"content": "hel"}}]},
        {"choices": [{"delta": {"content": "lo"}}]},
        {
            "choices": [
                {
                    "delta": {
                        "tool_calls": [
                            {
                                "index": 0,
                                "id": "c1",
                                "function": {
                                    "name": "read_file",
                                    "arguments": '{"path": "a.txt"}',
                                },
                            }
                        ]
                    }
                }
            ]
        },
        {"usage": {"prompt_tokens": 12, "completion_tokens": 5}},
    ]
    body = "".join(f"data: {json.dumps(chunk)}\n\n" for chunk in chunks)
    body += "data: [DONE]\n\n"

    def handler(request):
        payload = json.loads(request.content)
        assert payload["stream"] is True
        assert payload["model"] == "test-model"
        return httpx.Response(
            200,
            content=body.encode("utf-8"),
            headers={"content-type": "text/event-stream"},
        )

    llm = OpenAICompatibleLLM(
        _config(), transport=httpx.MockTransport(handler)
    )
    seen = []
    message = llm.stream(
        "sys",
        [{"role": "user", "content": "hi"}],
        None,
        seen.append,
    )

    assert seen == ["hel", "lo"]
    assert message.content[0].type == "text"
    assert message.content[0].text == "hello"
    tool_block = message.content[1]
    assert tool_block.type == "tool_use"
    assert tool_block.id == "c1"
    assert tool_block.name == "read_file"
    assert tool_block.input == {"path": "a.txt"}
    assert message.usage.input_tokens == 12
    assert message.usage.output_tokens == 5


def test_complete_returns_text():
    def handler(request):
        return httpx.Response(
            200, json={"choices": [{"message": {"content": "summary"}}]}
        )

    llm = OpenAICompatibleLLM(
        _config(), transport=httpx.MockTransport(handler)
    )
    assert llm.complete("sys", [{"role": "user", "content": "hi"}]) == "summary"


def test_http_error_becomes_llm_error():
    import pytest

    from xingcha.errors import LLMError

    def handler(request):
        return httpx.Response(500, json={"error": "boom"})

    llm = OpenAICompatibleLLM(
        _config(), transport=httpx.MockTransport(handler)
    )
    with pytest.raises(LLMError):
        llm.complete("sys", [{"role": "user", "content": "hi"}])
