"""Configuration loading.

Lookup order for the file: --config > ./config.toml > ~/.xingcha/config.toml.
Value precedence: CLI overrides > environment variables > file > defaults.
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from .errors import ConfigError


CONFIG_NAME = "config.toml"
HOME_CONFIG = Path.home() / ".xingcha" / CONFIG_NAME

_VALID_MODES = {"ask", "auto", "deny"}
_VALID_SHELLS = {"auto", "powershell", "bash"}
_VALID_AUTH = {"auto", "bearer", "x-api-key"}


@dataclass
class ProviderConfig:
    base_url: str = "https://api.deepseek.com/anthropic"
    api_key: str = ""
    model: str = "deepseek-flash"
    max_tokens: int = 8192
    temperature: float | None = None
    auth_scheme: str = "auto"  # auto | bearer | x-api-key


@dataclass
class AgentConfig:
    max_turns: int = 100
    max_context_tokens: int = 120_000
    compact_ratio: float = 0.85
    system_prompt_extra: str = ""


@dataclass
class PermissionConfig:
    mode: str = "ask"  # ask | auto | deny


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
class Config:
    provider: ProviderConfig = field(default_factory=ProviderConfig)
    agent: AgentConfig = field(default_factory=AgentConfig)
    permissions: PermissionConfig = field(default_factory=PermissionConfig)
    shell: ShellConfig = field(default_factory=ShellConfig)
    ui: UIConfig = field(default_factory=UIConfig)
    source: Path | None = None


def _find_config(explicit: str | None) -> Path | None:
    if explicit:
        path = Path(explicit).expanduser()
        if not path.is_file():
            raise ConfigError(f"config file not found: {path}")
        return path
    cwd_config = Path.cwd() / CONFIG_NAME
    if cwd_config.is_file():
        return cwd_config
    if HOME_CONFIG.is_file():
        return HOME_CONFIG
    return None


def _apply(cfg: Config, data: dict) -> None:
    provider = data.get("provider") or {}
    if isinstance(provider, dict):
        for key in ("base_url", "api_key", "model", "auth_scheme"):
            if key in provider:
                setattr(cfg.provider, key, str(provider[key]))
        if "max_tokens" in provider:
            cfg.provider.max_tokens = int(provider["max_tokens"])
        if "temperature" in provider:
            cfg.provider.temperature = float(provider["temperature"])

    agent = data.get("agent") or {}
    if isinstance(agent, dict):
        for key in ("max_turns", "max_context_tokens"):
            if key in agent:
                setattr(cfg.agent, key, int(agent[key]))
        if "compact_ratio" in agent:
            cfg.agent.compact_ratio = float(agent["compact_ratio"])
        if "system_prompt_extra" in agent:
            cfg.agent.system_prompt_extra = str(agent["system_prompt_extra"])

    permissions = data.get("permissions") or {}
    if isinstance(permissions, dict) and "mode" in permissions:
        cfg.permissions.mode = str(permissions["mode"])

    shell = data.get("shell") or {}
    if isinstance(shell, dict):
        if "program" in shell:
            cfg.shell.program = str(shell["program"])
        if "timeout" in shell:
            cfg.shell.timeout = int(shell["timeout"])

    ui = data.get("ui") or {}
    if isinstance(ui, dict):
        if "banner" in ui:
            cfg.ui.banner = bool(ui["banner"])
        if "text" in ui:
            cfg.ui.text = str(ui["text"])
        if "font" in ui:
            cfg.ui.font = str(ui["font"])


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
) -> Config:
    cfg = Config()

    source = _find_config(path)
    if source is not None:
        try:
            with source.open("rb") as fh:
                data = tomllib.load(fh)
        except tomllib.TOMLDecodeError as exc:
            raise ConfigError(f"invalid TOML in {source}: {exc}") from exc
        cfg.source = source
        _apply(cfg, data)

    env = os.environ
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
    if cfg.provider.max_tokens <= 0:
        raise ConfigError("provider.max_tokens must be positive")
    if cfg.agent.compact_ratio <= 0 or cfg.agent.compact_ratio > 1:
        raise ConfigError("agent.compact_ratio must be in (0, 1]")
    if not cfg.provider.api_key:
        raise ConfigError(
            "no API key configured. Put api_key in config.toml, or set "
            "XINGCHA_API_KEY / ASTRA_API_KEY / MYAGENT_API_KEY / "
            "ANTHROPIC_AUTH_TOKEN / ANTHROPIC_API_KEY."
        )
    if not cfg.provider.model:
        raise ConfigError("provider.model is empty")

    return cfg
