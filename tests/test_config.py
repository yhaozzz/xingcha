from __future__ import annotations

import pytest

from xingcha import config as config_module
from xingcha.config import ConfigError, dump_config, load_config

_ENV_KEYS = (
    "XINGCHA_BASE_URL",
    "XINGCHA_API_KEY",
    "XINGCHA_MODEL",
    "XINGCHA_PROFILE",
    "XINGCHA_PROTOCOL",
    "ASTRA_BASE_URL",
    "ASTRA_API_KEY",
    "ASTRA_MODEL",
    "MYAGENT_BASE_URL",
    "MYAGENT_API_KEY",
    "MYAGENT_MODEL",
    "ANTHROPIC_BASE_URL",
    "ANTHROPIC_AUTH_TOKEN",
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_MODEL",
)


def _clear_env(monkeypatch):
    for key in _ENV_KEYS:
        monkeypatch.delenv(key, raising=False)


def _write(path, text):
    path.write_text(text, encoding="utf-8")
    return path


def test_loads_values_and_defaults(tmp_path, monkeypatch):
    _clear_env(monkeypatch)
    path = _write(
        tmp_path / "config.toml",
        '[provider]\napi_key = "sk-test"\nmodel = "my-model"\n'
        '[ui]\ntext = "星槎"\n',
    )
    cfg = load_config(str(path))
    assert cfg.provider.api_key == "sk-test"
    assert cfg.provider.model == "my-model"
    assert cfg.ui.text == "星槎"
    assert cfg.permissions.mode == "ask"
    assert cfg.shell.program == "auto"
    assert cfg.sources == [path]


def test_env_overrides_file(tmp_path, monkeypatch):
    _clear_env(monkeypatch)
    path = _write(
        tmp_path / "config.toml",
        '[provider]\napi_key = "from-file"\nmodel = "m"\n',
    )
    monkeypatch.setenv("XINGCHA_MODEL", "from-env")
    cfg = load_config(str(path))
    assert cfg.provider.model == "from-env"


def test_missing_api_key_raises(tmp_path, monkeypatch):
    _clear_env(monkeypatch)
    path = _write(tmp_path / "config.toml", '[provider]\nmodel = "m"\n')
    with pytest.raises(ConfigError):
        load_config(str(path))


def test_dump_allows_missing_key(tmp_path, monkeypatch):
    _clear_env(monkeypatch)
    path = _write(tmp_path / "config.toml", '[provider]\nmodel = "m"\n')
    cfg = load_config(str(path), require_api_key=False)
    assert cfg.provider.api_key == ""


def test_layering_home_project_override(tmp_path, monkeypatch):
    _clear_env(monkeypatch)
    home = _write(
        tmp_path / "home.toml",
        '[provider]\napi_key = "sk-home"\nmodel = "home-model"\nmax_tokens = 1000\n',
    )
    _write(
        tmp_path / "config.toml",
        '[provider]\nmodel = "project-model"\n',
    )
    _write(tmp_path / "xingcha.toml", "[agent]\nmax_turns = 7\n")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(config_module, "HOME_CONFIG", home)

    cfg = load_config()
    assert cfg.provider.api_key == "sk-home"
    assert cfg.provider.model == "project-model"
    assert cfg.provider.max_tokens == 1000
    assert cfg.agent.max_turns == 7
    assert [path.name for path in cfg.sources] == [
        "home.toml",
        "config.toml",
        "xingcha.toml",
    ]


def test_profile_overlay(tmp_path, monkeypatch):
    _clear_env(monkeypatch)
    path = _write(
        tmp_path / "config.toml",
        '[provider]\napi_key = "sk-test"\nmodel = "base"\n'
        '[profiles.fast.provider]\nmodel = "fast-model"\n'
        "[profiles.fast.agent]\nmax_turns = 5\n",
    )
    cfg = load_config(str(path), profile="fast")
    assert cfg.provider.model == "fast-model"
    assert cfg.agent.max_turns == 5
    assert cfg.profile == "fast"


def test_unknown_profile_raises(tmp_path, monkeypatch):
    _clear_env(monkeypatch)
    path = _write(
        tmp_path / "config.toml",
        '[provider]\napi_key = "sk-test"\nmodel = "m"\n',
    )
    with pytest.raises(ConfigError):
        load_config(str(path), profile="missing")


def test_dump_masks_api_key(tmp_path, monkeypatch):
    _clear_env(monkeypatch)
    path = _write(
        tmp_path / "config.toml",
        '[provider]\napi_key = "sk-1234567890abcdef"\nmodel = "m"\n',
    )
    cfg = load_config(str(path))
    dumped = dump_config(cfg)
    assert "sk-1234567890abcdef" not in dumped
    assert "sk-1" in dumped
    assert "cdef" in dumped


def test_protocol_parsed(tmp_path, monkeypatch):
    _clear_env(monkeypatch)
    path = _write(
        tmp_path / "config.toml",
        '[provider]\napi_key = "sk-test"\nmodel = "m"\nprotocol = "openai"\n',
    )
    cfg = load_config(str(path))
    assert cfg.provider.protocol == "openai"


def test_bad_protocol_raises(tmp_path, monkeypatch):
    _clear_env(monkeypatch)
    path = _write(
        tmp_path / "config.toml",
        '[provider]\napi_key = "sk-test"\nmodel = "m"\nprotocol = "bogus"\n',
    )
    with pytest.raises(ConfigError):
        load_config(str(path))


def test_mcp_servers_parsed(tmp_path, monkeypatch):
    _clear_env(monkeypatch)
    path = _write(
        tmp_path / "config.toml",
        '[provider]\napi_key = "sk-test"\nmodel = "m"\n'
        '[mcp.servers.fake]\ncommand = "python"\nargs = ["-m", "x"]\n'
        "read_only = true\ntimeout = 15\n",
    )
    cfg = load_config(str(path))
    server = cfg.mcp.servers["fake"]
    assert server.command == "python"
    assert server.args == ["-m", "x"]
    assert server.read_only is True
    assert server.timeout == 15


def test_mcp_server_requires_command(tmp_path, monkeypatch):
    _clear_env(monkeypatch)
    path = _write(
        tmp_path / "config.toml",
        '[provider]\napi_key = "sk-test"\nmodel = "m"\n'
        "[mcp.servers.bad]\nread_only = true\n",
    )
    with pytest.raises(ConfigError):
        load_config(str(path))
