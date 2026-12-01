from __future__ import annotations

import pytest

from xingcha.config import ConfigError, load_config

_ENV_KEYS = (
    "XINGCHA_BASE_URL",
    "XINGCHA_API_KEY",
    "XINGCHA_MODEL",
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


def test_loads_values_and_defaults(tmp_path, monkeypatch):
    _clear_env(monkeypatch)
    path = tmp_path / "config.toml"
    path.write_text(
        '[provider]\napi_key = "sk-test"\nmodel = "my-model"\n'
        '[ui]\ntext = "星槎"\n',
        encoding="utf-8",
    )
    cfg = load_config(str(path))
    assert cfg.provider.api_key == "sk-test"
    assert cfg.provider.model == "my-model"
    assert cfg.ui.text == "星槎"
    assert cfg.permissions.mode == "ask"
    assert cfg.shell.program == "auto"


def test_env_overrides_file(tmp_path, monkeypatch):
    _clear_env(monkeypatch)
    path = tmp_path / "config.toml"
    path.write_text('[provider]\napi_key = "from-file"\nmodel = "m"\n', encoding="utf-8")
    monkeypatch.setenv("XINGCHA_MODEL", "from-env")
    cfg = load_config(str(path))
    assert cfg.provider.model == "from-env"


def test_missing_api_key_raises(tmp_path, monkeypatch):
    _clear_env(monkeypatch)
    path = tmp_path / "config.toml"
    path.write_text('[provider]\nmodel = "m"\n', encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(str(path))
