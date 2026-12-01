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


def test_markdown_code_styles_are_light(tmp_path):
    async def scenario():
        app = XingchaTUI(_config(), tmp_path, Session.new(tmp_path))
        async with app.run_test(size=(100, 30)) as pilot:
            await pilot.pause()
            for name in ("markdown.code", "markdown.code_block"):
                style = app.console.get_style(name)
                assert style.bgcolor is not None
                assert style.bgcolor.get_truecolor() != (0, 0, 0)

    asyncio.run(scenario())


def test_question_dividers_and_navigation(tmp_path):
    async def scenario():
        app = XingchaTUI(_config(), tmp_path, Session.new(tmp_path))
        async with app.run_test(size=(100, 30)) as pilot:
            await pilot.pause()
            app._write_question("first question")
            app._write_question("second question")
            assert len(app._question_marks) == 2

            await pilot.press("ctrl+up")
            await pilot.press("ctrl+down")
            app.action_previous_question()
            app.action_next_question()
            await pilot.pause()
            assert app.is_running

    asyncio.run(scenario())
