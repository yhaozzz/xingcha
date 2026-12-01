"""Minimal MCP (Model Context Protocol) client over stdio.

Implements the client side of the tools capability: launch a server, perform
``initialize``, call ``tools/list`` and expose each remote tool to the agent as
``mcp__<server>__<tool>``. Transport is newline-delimited JSON-RPC 2.0.
Servers are optional and start lazily at agent construction when configured.
"""

from __future__ import annotations

import json
import os
import queue
import subprocess
import threading
import time
from typing import Callable

from ..config import MCPServerConfig
from ..errors import ToolError
from ..tools.registry import Tool


PROTOCOL_VERSION = "2024-11-05"


class MCPError(RuntimeError):
    pass


class MCPClient:
    def __init__(self, name: str, cfg: MCPServerConfig):
        self.name = name
        self.cfg = cfg
        env = os.environ.copy()
        env.update(cfg.env)
        self._proc = subprocess.Popen(
            [cfg.command, *cfg.args],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            cwd=cfg.cwd or None,
            env=env,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
        self._queue: queue.Queue[str] = queue.Queue()
        self._lock = threading.Lock()
        self._next_id = 0
        self._closed = False
        self._reader = threading.Thread(target=self._read_loop, daemon=True)
        self._reader.start()

    def _read_loop(self) -> None:
        assert self._proc.stdout is not None
        for line in self._proc.stdout:
            line = line.strip()
            if line:
                self._queue.put(line)
        self._closed = True

    def _send(self, message: dict) -> None:
        if self._proc.stdin is None:
            raise MCPError(f"MCP server {self.name!r} is not running")
        self._proc.stdin.write(json.dumps(message, ensure_ascii=False) + "\n")
        self._proc.stdin.flush()

    def _request(self, method: str, params: dict | None = None) -> dict:
        with self._lock:
            self._next_id += 1
            request_id = self._next_id
            self._send(
                {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "method": method,
                    "params": params or {},
                }
            )
            deadline = time.time() + max(1, self.cfg.timeout)
            while True:
                remaining = deadline - time.time()
                if remaining <= 0:
                    raise MCPError(f"MCP request {method!r} timed out")
                try:
                    line = self._queue.get(timeout=min(remaining, 0.5))
                except queue.Empty:
                    if self._closed:
                        raise MCPError(f"MCP server {self.name!r} exited")
                    continue
                try:
                    message = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if message.get("id") != request_id:
                    continue
                if "error" in message:
                    error = message["error"]
                    raise MCPError(
                        f"MCP error {error.get('code')}: {error.get('message')}"
                    )
                return message.get("result") or {}

    def _notify(self, method: str) -> None:
        with self._lock:
            self._send({"jsonrpc": "2.0", "method": method, "params": {}})

    def initialize(self) -> dict:
        result = self._request(
            "initialize",
            {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "xingcha", "version": "0.4"},
            },
        )
        self._notify("notifications/initialized")
        return result

    def list_tools(self) -> list[dict]:
        result = self._request("tools/list")
        tools = result.get("tools") or []
        return [
            item
            for item in tools
            if isinstance(item, dict) and item.get("name")
        ]

    def call_tool(self, name: str, arguments: dict) -> str:
        result = self._request(
            "tools/call", {"name": name, "arguments": arguments}
        )
        parts = []
        for item in result.get("content") or []:
            if isinstance(item, dict) and item.get("type") == "text":
                parts.append(str(item.get("text", "")))
        text = "\n".join(part for part in parts if part)
        if result.get("isError"):
            raise ToolError(text or "MCP tool failed", code="MCP_ERROR")
        return text or "(no output)"

    def close(self) -> None:
        try:
            if self._proc.stdin is not None:
                self._proc.stdin.close()
        except Exception:
            pass
        try:
            self._proc.terminate()
            self._proc.wait(timeout=3)
        except Exception:
            try:
                self._proc.kill()
            except Exception:
                pass


class MCPManager:
    """Owns MCP server processes and exposes their tools as Tool objects."""

    def __init__(
        self,
        servers: dict[str, MCPServerConfig],
        *,
        warn: Callable[[str], None] | None = None,
    ):
        self.clients: dict[str, MCPClient] = {}
        self.tools: dict[str, Tool] = {}
        for name, cfg in servers.items():
            if not cfg.command:
                if warn is not None:
                    warn(f"mcp server {name!r} has no command; skipped")
                continue
            client = None
            try:
                client = MCPClient(name, cfg)
                client.initialize()
                remote_tools = client.list_tools()
            except Exception as exc:
                if warn is not None:
                    warn(f"mcp server {name!r} failed: {exc}")
                if client is not None:
                    client.close()
                continue
            self.clients[name] = client
            for remote in remote_tools:
                exposed = f"mcp__{name}__{remote['name']}"
                annotations = remote.get("annotations") or {}
                read_only = bool(annotations.get("readOnlyHint")) or cfg.read_only
                self.tools[exposed] = Tool(
                    name=exposed,
                    description=(
                        f"[mcp:{name}] "
                        f"{remote.get('description') or remote['name']}"
                    ),
                    schema=remote.get("inputSchema")
                    or {"type": "object", "properties": {}},
                    handler=self._make_handler(name, remote["name"]),
                    read_only=read_only,
                    concurrency_safe=read_only,
                )

    def _make_handler(self, server_name: str, tool_name: str):
        def handler(ctx, **kwargs):
            client = self.clients.get(server_name)
            if client is None:
                raise ToolError(
                    f"MCP server {server_name!r} is not running",
                    code="MCP_ERROR",
                )
            return client.call_tool(tool_name, kwargs)

        return handler

    def close(self) -> None:
        for client in self.clients.values():
            client.close()
        self.clients.clear()
