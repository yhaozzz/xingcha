from __future__ import annotations

import sys
import types

from xingcha.config import MCPServerConfig
from xingcha.core.agent import Agent
from xingcha.core.mcp import MCPManager
from xingcha.core.permissions import PermissionManager


SERVER_SOURCE = '''
import json
import sys

for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    message = json.loads(line)
    request_id = message.get("id")
    if request_id is None:
        continue
    method = message.get("method")
    if method == "initialize":
        result = {
            "protocolVersion": "2024-11-05",
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "fake", "version": "0"},
        }
    elif method == "tools/list":
        result = {
            "tools": [
                {
                    "name": "echo",
                    "description": "Echo text",
                    "inputSchema": {
                        "type": "object",
                        "properties": {"text": {"type": "string"}},
                        "required": ["text"],
                    },
                }
            ]
        }
    elif method == "tools/call":
        arguments = (message.get("params") or {}).get("arguments") or {}
        result = {
            "content": [
                {"type": "text", "text": "echo: " + str(arguments.get("text", ""))}
            ]
        }
    else:
        result = {}
    sys.stdout.write(
        json.dumps({"jsonrpc": "2.0", "id": request_id, "result": result}) + "\\n"
    )
    sys.stdout.flush()
'''


class StubUI:
    color = False
    interactive = False

    def info(self, text):
        pass

    def warn(self, text):
        pass

    def error(self, text):
        pass

    def flush_stream(self):
        pass

    def tool_start(self, *args, **kwargs):
        pass

    def tool_end(self, *args, **kwargs):
        pass

    def confirm(self, question):
        return "no"


def _write_server(tmp_path):
    path = tmp_path / "mcp_server.py"
    path.write_text(SERVER_SOURCE, encoding="utf-8")
    return path


def _server_config(script):
    return MCPServerConfig(
        command=sys.executable, args=[str(script)], timeout=10
    )


def test_mcp_manager_lists_and_calls(tmp_path):
    script = _write_server(tmp_path)
    warnings = []
    manager = MCPManager({"fake": _server_config(script)}, warn=warnings.append)
    try:
        assert warnings == []
        assert "mcp__fake__echo" in manager.tools
        tool = manager.tools["mcp__fake__echo"]
        assert tool.schema["required"] == ["text"]
        ctx = types.SimpleNamespace()
        assert tool.handler(ctx, text="hi") == "echo: hi"
    finally:
        manager.close()


def test_mcp_manager_warns_on_bad_server():
    warnings = []
    manager = MCPManager(
        {"bad": MCPServerConfig(command="definitely-not-a-real-binary-xyz")},
        warn=warnings.append,
    )
    assert manager.tools == {}
    assert warnings
    manager.close()


def test_agent_exposes_mcp_tools(tmp_path):
    script = _write_server(tmp_path)
    manager = MCPManager({"fake": _server_config(script)})
    ui = StubUI()
    config = types.SimpleNamespace(
        agent=types.SimpleNamespace(system_prompt_extra="", max_turns=3),
        permissions=types.SimpleNamespace(
            mode="auto", allow=[], deny=[], workspace=""
        ),
    )
    agent = Agent(
        config=config,
        llm=None,
        session=None,
        permissions=PermissionManager("auto", ui),
        ui=ui,
        cwd=tmp_path,
        mcp=manager,
    )
    try:
        assert "mcp__fake__echo" in agent.tool_table
        names = {item["name"] for item in agent.tools}
        assert "mcp__fake__echo" in names
    finally:
        manager.close()
