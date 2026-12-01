"""Configuration loading.

File layers (later layers win), unless ``--config`` is given:

1. ``~/.xingcha/config.toml``
2. ``./config.toml``
3. ``./xingcha.toml``

A selected profile (``--profile``, ``XINGCHA_PROFILE`` or ``[agent] profile``)
is deep-merged on top of the file layers, then environment variables and CLI
overrides apply. Use ``dump_config()`` to inspect the resolved result with the
API key masked.
"""

from __future__ import annotations

import copy
import json
import os
import tomllib
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .errors import ConfigError


CONFIG_NAME = "config.toml"
PROJECT_OVERRIDE_NAME = "xingcha.toml"
HOME_CONFIG = Path.home() / ".xingcha" / CONFIG_NAME

_VALID_MODES = {"ask", "auto", "deny", "plan"}
_VALID_SHELLS = {"auto", "powershell", "bash"}
_VALID_AUTH = {"auto", "bearer", "x-api-key"}
_VALID_PROTOCOLS = {"anthropic", "openai"}


@dataclass
class ProviderConfig:
    base_url: str = "https://api.deepseek.com/anthropic"
    api_key: str = ""
    model: str = "deepseek-flash"
    max_tokens: int = 8192
    temperature: float | None = None
    auth_scheme: str = "auto"  # auto | bearer | x-api-key
    protocol: str = "anthropic"  # anthropic | openai


@dataclass
class AgentConfig:
    max_turns: int = 100
    max_context_tokens: int = 120_000
    compact_ratio: float = 0.85
    system_prompt_extra: str = ""


@dataclass
class PermissionConfig:
    mode: str = "ask"  # ask | auto | deny | plan
    allow: list[str] = field(default_factory=list)
    deny: list[str] = field(default_factory=list)
    workspace: str = ""


@dataclass
class ShellConfig:
    program: str = "auto"  # auto | powershell | bash
    timeout: int = 120


@dataclass
class UIConfig:
    banner: bool = True
    text: str = "星槎"
    font: str = "slant"


@dataclass
class MCPServerConfig:
    command: str = ""
    args: list[str] = field(default_factory=list)
    env: dict[str, str] = field(default_factory=dict)
    cwd: str = ""
    read_only: bool = False
    timeout: int = 60


@dataclass
class MCPConfig:
    servers: dict[str, MCPServerConfig] = field(default_factory=dict)


@dataclass
class Config:
    provider: ProviderConfig = field(default_factory=ProviderConfig)
    agent: AgentConfig = field(default_factory=AgentConfig)
    permissions: PermissionConfig = field(default_factory=PermissionConfig)
    shell: ShellConfig = field(default_factory=ShellConfig)
    ui: UIConfig = field(default_factory=UIConfig)
    mcp: MCPConfig = field(default_factory=MCPConfig)
    profile: str = ""
    sources: list[Path] = field(default_factory=list)


def _layer_paths(explicit: str | None) -> list[Path]:
    if explicit:
        path = Path(explicit).expanduser()
        if not path.is_file():
            raise ConfigError(f"config file not found: {path}")
        return [path]
    candidates = [
        HOME_CONFIG,
        Path.cwd() / CONFIG_NAME,
        Path.cwd() / PROJECT_OVERRIDE_NAME,
    ]
    layers: list[Path] = []
    for path in candidates:
        if path.is_file() and path not in layers:
            layers.append(path)
    return layers


def _deep_merge(base: dict, overlay: dict) -> dict:
    result = copy.deepcopy(base)
    for key, value in overlay.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def _section(data: dict, name: str) -> dict:
    value = data.get(name)
    return value if isinstance(value, dict) else {}


def _apply(cfg: Config, data: dict) -> None:
    provider = _section(data, "provider")
    for key in ("base_url", "api_key", "model", "auth_scheme", "protocol"):
        if key in provider:
            setattr(cfg.provider, key, str(provider[key]))
    if "max_tokens" in provider:
        cfg.provider.max_tokens = int(provider["max_tokens"])
    if "temperature" in provider:
        cfg.provider.temperature = float(provider["temperature"])

    agent = _section(data, "agent")
    for key in ("max_turns", "max_context_tokens"):
        if key in agent:
            setattr(cfg.agent, key, int(agent[key]))
    if "compact_ratio" in agent:
        cfg.agent.compact_ratio = float(agent["compact_ratio"])
    if "system_prompt_extra" in agent:
        cfg.agent.system_prompt_extra = str(agent["system_prompt_extra"])

    permissions = _section(data, "permissions")
    if "mode" in permissions:
        cfg.permissions.mode = str(permissions["mode"])
    if isinstance(permissions.get("allow"), list):
        cfg.permissions.allow = [str(item) for item in permissions["allow"]]
    if isinstance(permissions.get("deny"), list):
        cfg.permissions.deny = [str(item) for item in permissions["deny"]]
    if "workspace" in permissions:
        cfg.permissions.workspace = str(permissions["workspace"])

    shell = _section(data, "shell")
    if "program" in shell:
        cfg.shell.program = str(shell["program"])
    if "timeout" in shell:
        cfg.shell.timeout = int(shell["timeout"])

    ui = _section(data, "ui")
    if "banner" in ui:
        cfg.ui.banner = bool(ui["banner"])
    if "text" in ui:
        cfg.ui.text = str(ui["text"])
    if "font" in ui:
        cfg.ui.font = str(ui["font"])

    mcp = _section(data, "mcp")
    servers = mcp.get("servers")
    if isinstance(servers, dict):
        for name, raw in servers.items():
            if not isinstance(raw, dict):
                continue
            cfg.mcp.servers[str(name)] = MCPServerConfig(
                command=str(raw.get("command", "")),
                args=[str(item) for item in raw.get("args") or []],
                env={
                    str(key): str(value)
                    for key, value in (raw.get("env") or {}).items()
                },
                cwd=str(raw.get("cwd", "")),
                read_only=bool(raw.get("read_only", False)),
                timeout=int(raw.get("timeout", 60)),
            )


def _first(*values: str | None) -> str | None:
    for value in values:
        if value:
            return value
    return None


def load_config(
    path: str | None = None,
    *,
    base_url: str | None = None,
    api_key: str | None = None,
    model: str | None = None,
    permission_mode: str | None = None,
    profile: str | None = None,
    protocol: str | None = None,
    require_api_key: bool = True,
) -> Config:
    data: dict = {}
    sources: list[Path] = []
    for layer in _layer_paths(path):
        try:
            with layer.open("rb") as fh:
                layer_data = tomllib.load(fh)
        except tomllib.TOMLDecodeError as exc:
            raise ConfigError(f"invalid TOML in {layer}: {exc}") from exc
        data = _deep_merge(data, layer_data)
        sources.append(layer)

    env = os.environ
    agent_data = _section(data, "agent")
    selected_profile = _first(
        profile,
        env.get("XINGCHA_PROFILE"),
        str(agent_data.get("profile") or ""),
    ) or ""
    if selected_profile:
        profiles = data.get("profiles")
        if not isinstance(profiles, dict) or selected_profile not in profiles:
            available = sorted(profiles) if isinstance(profiles, dict) else []
            raise ConfigError(
                f"unknown profile {selected_profile!r}; available: {available}"
            )
        overlay = profiles[selected_profile]
        if isinstance(overlay, dict):
            data = _deep_merge(data, overlay)

    cfg = Config(sources=sources, profile=selected_profile)
    _apply(cfg, data)

    cfg.provider.base_url = _first(
        base_url,
        env.get("XINGCHA_BASE_URL"),
        env.get("ASTRA_BASE_URL"),
        env.get("MYAGENT_BASE_URL"),
        env.get("ANTHROPIC_BASE_URL"),
        cfg.provider.base_url,
    ) or ""
    cfg.provider.api_key = _first(
        api_key,
        env.get("XINGCHA_API_KEY"),
        env.get("ASTRA_API_KEY"),
        env.get("MYAGENT_API_KEY"),
        env.get("ANTHROPIC_AUTH_TOKEN"),
        env.get("ANTHROPIC_API_KEY"),
        cfg.provider.api_key,
    ) or ""
    cfg.provider.model = _first(
        model,
        env.get("XINGCHA_MODEL"),
        env.get("ASTRA_MODEL"),
        env.get("MYAGENT_MODEL"),
        env.get("ANTHROPIC_MODEL"),
        cfg.provider.model,
    ) or ""
    cfg.provider.protocol = _first(
        protocol,
        env.get("XINGCHA_PROTOCOL"),
        cfg.provider.protocol,
    ) or "anthropic"
    if permission_mode:
        cfg.permissions.mode = permission_mode

    if cfg.permissions.mode not in _VALID_MODES:
        raise ConfigError(
            f"permissions.mode must be one of {sorted(_VALID_MODES)}, "
            f"got {cfg.permissions.mode!r}"
        )
    if cfg.shell.program not in _VALID_SHELLS:
        raise ConfigError(
            f"shell.program must be one of {sorted(_VALID_SHELLS)}, "
            f"got {cfg.shell.program!r}"
        )
    if cfg.provider.auth_scheme not in _VALID_AUTH:
        raise ConfigError(
            f"provider.auth_scheme must be one of {sorted(_VALID_AUTH)}, "
            f"got {cfg.provider.auth_scheme!r}"
        )
    if cfg.provider.protocol not in _VALID_PROTOCOLS:
        raise ConfigError(
            f"provider.protocol must be one of {sorted(_VALID_PROTOCOLS)}, "
            f"got {cfg.provider.protocol!r}"
        )
    if cfg.provider.max_tokens <= 0:
        raise ConfigError("provider.max_tokens must be positive")
    for name, server in cfg.mcp.servers.items():
        if not server.command:
            raise ConfigError(f"mcp.servers.{name}.command is required")
    if cfg.agent.compact_ratio <= 0 or cfg.agent.compact_ratio > 1:
        raise ConfigError("agent.compact_ratio must be in (0, 1]")
    if require_api_key and not cfg.provider.api_key:
        raise ConfigError(
            "no API key configured. Put api_key in config.toml, or set "
            "XINGCHA_API_KEY / ASTRA_API_KEY / MYAGENT_API_KEY / "
            "ANTHROPIC_AUTH_TOKEN / ANTHROPIC_API_KEY."
        )
    if not cfg.provider.model:
        raise ConfigError("provider.model is empty")

    return cfg


def _mask(secret: str) -> str:
    if not secret:
        return ""
    if len(secret) <= 8:
        return "***"
    return f"{secret[:4]}…{secret[-4:]}"


def dump_config(cfg: Config) -> str:
    """Resolved configuration as JSON, with the API key masked."""
    data = asdict(cfg)
    data["provider"]["api_key"] = _mask(cfg.provider.api_key)
    data["sources"] = [str(item) for item in cfg.sources]
    return json.dumps(data, ensure_ascii=False, indent=2)
