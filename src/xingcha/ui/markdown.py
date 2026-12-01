"""Markdown rendering and lightweight LaTeX conversion for the TUI.

Rich's Markdown renderable handles headings, lists, emphasis, tables, code
blocks and links. LaTeX math is not supported by Rich, so we convert common
commands to Unicode (``\\alpha`` -> α, ``x^2`` -> x², ``\\frac{a}{b}`` ->
``(a)/(b)``), render display math as a fenced block and inline math as a code
span. This is a readability aid, not a typesetting engine.
"""

from __future__ import annotations

import re

from rich.markdown import Markdown
from rich.text import Text


_GREEK = {
    "\\alpha": "α", "\\beta": "β", "\\gamma": "γ", "\\delta": "δ",
    "\\epsilon": "ε", "\\varepsilon": "ε", "\\zeta": "ζ", "\\eta": "η",
    "\\theta": "θ", "\\vartheta": "ϑ", "\\iota": "ι", "\\kappa": "κ",
    "\\lambda": "λ", "\\mu": "μ", "\\nu": "ν", "\\xi": "ξ", "\\pi": "π",
    "\\rho": "ρ", "\\sigma": "σ", "\\tau": "τ", "\\upsilon": "υ",
    "\\phi": "φ", "\\varphi": "φ", "\\chi": "χ", "\\psi": "ψ",
    "\\omega": "ω", "\\Gamma": "Γ", "\\Delta": "Δ", "\\Theta": "Θ",
    "\\Lambda": "Λ", "\\Xi": "Ξ", "\\Pi": "Π", "\\Sigma": "Σ",
    "\\Phi": "Φ", "\\Psi": "Ψ", "\\Omega": "Ω",
}

_SYMBOLS = {
    **_GREEK,
    "\\times": "×", "\\cdot": "·", "\\pm": "±", "\\mp": "∓",
    "\\leq": "≤", "\\le": "≤", "\\geq": "≥", "\\ge": "≥",
    "\\neq": "≠", "\\ne": "≠", "\\approx": "≈", "\\equiv": "≡",
    "\\sim": "∼", "\\propto": "∝", "\\infty": "∞", "\\partial": "∂",
    "\\nabla": "∇", "\\sum": "Σ", "\\prod": "Π", "\\int": "∫",
    "\\iint": "∬", "\\oint": "∮", "\\rightarrow": "→", "\\to": "→",
    "\\leftarrow": "←", "\\Rightarrow": "⇒", "\\in": "∈",
    "\\notin": "∉", "\\subset": "⊂", "\\subseteq": "⊆", "\\cup": "∪",
    "\\cap": "∩", "\\forall": "∀", "\\exists": "∃", "\\emptyset": "∅",
    "\\angle": "∠", "\\perp": "⊥", "\\parallel": "∥", "\\cdots": "⋯",
    "\\ldots": "…", "\\dots": "…", "\\circ": "∘", "\\star": "⋆",
    "\\ast": "∗", "\\prime": "′", "\\degree": "°",
    "\\sin": "sin", "\\cos": "cos", "\\tan": "tan", "\\log": "log",
    "\\ln": "ln", "\\exp": "exp", "\\lim": "lim", "\\max": "max",
    "\\min": "min", "\\det": "det",
}

_SYMBOL_RE = re.compile(
    "|".join(re.escape(key) for key in sorted(_SYMBOLS, key=len, reverse=True))
)

_SUPER_CHARS = "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿⁱ"
_SUB_CHARS = "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎ₐₑᵢⱼₖₗₘₙₒₚᵣₛₜᵤᵥₓ"
_SUPER_MAP = str.maketrans("0123456789+-=()ni", _SUPER_CHARS)
_SUB_MAP = str.maketrans(
    "0123456789+-=()aeijklmnoprstuvx", _SUB_CHARS
)


def _to_super(text: str) -> str:
    if not text:
        return ""
    mapped = text.translate(_SUPER_MAP)
    if all(character in _SUPER_CHARS for character in mapped):
        return mapped
    return "^(" + text + ")"


def _to_sub(text: str) -> str:
    if not text:
        return ""
    mapped = text.translate(_SUB_MAP)
    if all(character in _SUB_CHARS for character in mapped):
        return mapped
    return "_(" + text + ")"


def convert_math(expression: str) -> str:
    """Convert a small, common subset of LaTeX to readable Unicode."""
    text = expression.strip()
    text = text.replace("\\\\", " ; ")
    text = re.sub(r"\\text\s*\{([^{}]*)\}", r"\1", text)
    text = re.sub(
        r"\\(?:mathrm|mathbf|mathit|operatorname)\s*\{([^{}]*)\}", r"\1", text
    )
    for _ in range(3):
        text = re.sub(
            r"\\(?:d|t)?frac\s*\{([^{}]*)\}\s*\{([^{}]*)\}",
            r"(\1)/(\2)",
            text,
        )
    text = re.sub(
        r"\\sqrt\s*\[([^\]]*)\]\s*\{([^{}]*)\}",
        lambda match: _to_super(match.group(1)) + "√(" + match.group(2) + ")",
        text,
    )
    text = re.sub(r"\\sqrt\s*\{([^{}]*)\}", r"√(\1)", text)
    text = _SYMBOL_RE.sub(lambda match: _SYMBOLS[match.group(0)], text)
    text = text.replace("\\left", "").replace("\\right", "")
    text = re.sub(r"\^\s*\{([^{}]*)\}", lambda match: _to_super(match.group(1)), text)
    text = re.sub(r"\^\s*([0-9n])", lambda match: _to_super(match.group(1)), text)
    text = re.sub(r"_\s*\{([^{}]*)\}", lambda match: _to_sub(match.group(1)), text)
    text = re.sub(r"_\s*([0-9a-z])", lambda match: _to_sub(match.group(1)), text)
    text = (
        text.replace("\\,", " ")
        .replace("\\;", " ")
        .replace("\\quad", "  ")
        .replace("\\qquad", "    ")
        .replace("\\!", "")
    )
    text = re.sub(r"\\[a-zA-Z]+", lambda match: match.group(0)[1:], text)
    text = text.replace("{", "").replace("}", "").replace("\\", "")
    return re.sub(r"\s+", " ", text).strip()


def latex_to_unicode(text: str) -> str:
    """Convert inline and display math while leaving code untouched."""
    placeholders: list[str] = []

    def stash(match: re.Match) -> str:
        placeholders.append(match.group(0))
        return f"\x00{len(placeholders) - 1}\x00"

    protected = re.sub(r"```.*?```", stash, text, flags=re.S)
    protected = re.sub(r"`[^`\n]*`", stash, protected)

    def display(match: re.Match) -> str:
        return "\n\n```\n" + convert_math(match.group(1)) + "\n```\n\n"

    protected = re.sub(r"\$\$(.+?)\$\$", display, protected, flags=re.S)
    protected = re.sub(r"\\\[(.+?)\\\]", display, protected, flags=re.S)

    def inline(match: re.Match) -> str:
        return "`" + convert_math(match.group(1)) + "`"

    protected = re.sub(
        r"(?<!\\)\$(?!\s)([^$\n]+?)(?<!\s)\$(?!\d)", inline, protected
    )
    protected = re.sub(r"\\\((.+?)\\\)", inline, protected, flags=re.S)

    for index, chunk in enumerate(placeholders):
        protected = protected.replace(f"\x00{index}\x00", chunk)
    return protected


def render_assistant(text: str):
    """Render an assistant message as Markdown (with math converted)."""
    converted = latex_to_unicode(text.strip())
    if not converted:
        return Text("")
    return Markdown(converted, code_theme="default")
