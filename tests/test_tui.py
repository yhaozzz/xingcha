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


def test_tui_routes_busy_input(tmp_path):
    async def scenario():
        app = XingchaTUI(_config(), tmp_path, Session.new(tmp_path))
        async with app.run_test(size=(100, 30)) as pilot:
            await pilot.pause()

            class FakeAgent:
                def __init__(self):
                    self.cancelled = False
                    self.submitted = []
                    self.followups = []

                def cancel(self):
                    self.cancelled = True

                def submit(self, text):
                    self.submitted.append(text)

                def followup(self, text):
                    self.followups.append(text)

                def close(self):
                    pass

            agent = FakeAgent()
            app.agent = agent
            app._busy = True

            app.query_one("#input", Input).value = "停止"
            await pilot.press("enter")
            await pilot.pause()
            assert agent.cancelled

            app.query_one("#input", Input).value = "再检查一下"
            await pilot.press("enter")
            await pilot.pause()
            assert agent.submitted == ["再检查一下"]

            app.query_one("#input", Input).value = "/next 下一件事"
            await pilot.press("enter")
            await pilot.pause()
            assert agent.followups == ["下一件事"]

    asyncio.run(scenario())
