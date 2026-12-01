"""Startup banner.

The Chinese name is printed as pre-rendered half-block art (SimSun), so
printing the banner needs no font file or imaging library at runtime.
Non-Chinese text falls back to a figlet Latin banner.
"""

from __future__ import annotations

import shutil

from .cjk_art import ART_116, ART_96

_DEFAULT_TEXT = "星槎"

# Ethereal gradient: lavender -> ice blue -> mint.
_GRADIENT_RGB = ((196, 181, 253), (147, 197, 253), (167, 243, 208))


def render_banner(text: str, font: str = "slant") -> str:
    """Return banner art for *text*, sized to the current terminal."""
    if text.strip() == _DEFAULT_TEXT:
        try:
            columns = shutil.get_terminal_size((100, 30)).columns
        except (OSError, ValueError):
            columns = 100
        if columns >= 118:
            return ART_116
        if columns >= 98:
            return ART_96
    latin = text if text.isascii() else "XINGCHA"
    return render_ascii(latin, font)


def render_ascii(text: str, font: str = "slant") -> str:
    """Fallback: render Latin text with a figlet font."""
    try:
        from pyfiglet import Figlet
    except ImportError:
        return ""
    for candidate in (font, "slant", "standard"):
        try:
            rendered = Figlet(font=candidate, width=200).renderText(text)
        except Exception:
            continue
        rendered = rendered.rstrip("\n")
        if rendered.strip():
            return rendered
    return ""


def _lerp(a, b, t):
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def _row_color(index: int, total: int) -> tuple[int, int, int]:
    t = index / max(1, total - 1)
    if t <= 0.5:
        return _lerp(_GRADIENT_RGB[0], _GRADIENT_RGB[1], t * 2)
    return _lerp(_GRADIENT_RGB[1], _GRADIENT_RGB[2], (t - 0.5) * 2)


def paint_gradient(art: str, color: bool = True) -> str:
    """Color the art line by line with an ethereal gradient."""
    if not color:
        return art
    lines = art.splitlines()
    if not lines:
        return art
    painted = []
    for index, line in enumerate(lines):
        if not line.strip():
            painted.append("")
            continue
        r, g, b = _row_color(index, len(lines))
        painted.append(f"\033[38;2;{r};{g};{b}m{line}\033[0m")
    return "\n".join(painted)
