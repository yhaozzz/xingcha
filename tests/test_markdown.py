from __future__ import annotations

from rich.markdown import Markdown

from xingcha.ui.markdown import convert_math, latex_to_unicode, render_assistant


def test_inline_math_to_unicode():
    text = "能量 $E = m c^2$ 与 $\\alpha + \\beta$"
    converted = latex_to_unicode(text)
    assert "m c²" in converted
    assert "α + β" in converted
    assert "\\alpha" not in converted


def test_display_math_becomes_code_block():
    text = "前\n$$\n\\frac{a}{b} \\le \\sqrt{x}\n$$\n后"
    converted = latex_to_unicode(text)
    assert "```" in converted
    assert "(a)/(b)" in converted
    assert "√(x)" in converted
    assert "≤" in converted


def test_code_blocks_and_inline_code_are_untouched():
    text = "```python\nx = $y$\n```\n和 `$z$`"
    converted = latex_to_unicode(text)
    assert "x = $y$" in converted
    assert "`$z$`" in converted


def test_fraction_and_subscript():
    assert convert_math("\\frac{x_1}{y}") == "(x₁)/(y)"
    assert convert_math("v_{max}") == "vₘₐₓ"


def test_render_assistant_returns_markdown():
    assert isinstance(render_assistant("**hi**"), Markdown)
