from __future__ import annotations

import asyncio

from textual.widgets import Input

from xingcha.config import Config
from xingcha.core.session import Session
from xingcha.ui.tui import XingchaTUI


def _config():
    cfg = Config()
    cfg.provider.api_key = "sk-test"
    cfg.provider.base_url = "http://localhost/v1"
    cfg.ui.banner = False
    return cfg


def test_tui_starts_and_handles_help(tmp_path):
    async def scenario():
        app = XingchaTUI(_config(), tmp_path, Session.new(tmp_path))
        async with app.run_test(size=(100, 30)) as pilot:
            await pilot.pause()
            assert app.agent is not None
            app.query_one("#input", Input).value = "/help"
            await pilot.press("enter")
            await pilot.pause()
            assert app.is_running

    asyncio.run(scenario())
