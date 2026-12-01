"""Web fetching tool."""

from __future__ import annotations

import json
import re
from html.parser import HTMLParser

import httpx

from .registry import tool
from ..util import cap


class _TextExtractor(HTMLParser):
    BLOCK_TAGS = {
        "p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6",
        "section", "article", "header", "footer", "blockquote", "pre", "table",
        "ul", "ol", "main", "nav",
    }
    SKIP_TAGS = {"script", "style", "noscript", "svg", "head", "template"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP_TAGS:
            self._skip_depth += 1
        elif tag in self.BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP_TAGS and self._skip_depth:
            self._skip_depth -= 1
        elif tag in self.BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self._skip_depth:
            self.parts.append(data)

    def text(self) -> str:
        raw = "".join(self.parts)
        raw = re.sub(r"[ \t\r\f\v]+", " ", raw)
        raw = re.sub(r" *\n *", "\n", raw)
        raw = re.sub(r"\n{3,}", "\n\n", raw)
        return raw.strip()


def _html_to_text(html: str) -> str:
    parser = _TextExtractor()
    try:
        parser.feed(html)
        parser.close()
    except Exception:
        return html
    return parser.text()


@tool(
    "web_fetch",
    "Fetch a URL and return readable text (HTML is converted to plain text, "
    "JSON is pretty-printed).",
    {
        "type": "object",
        "properties": {
            "url": {"type": "string", "description": "http(s) URL to fetch."},
            "max_chars": {
                "type": "integer",
                "description": "Maximum characters to return. Default 20000.",
            },
        },
        "required": ["url"],
    },
    read_only=True,
    concurrency_safe=True,
)
def web_fetch(ctx, url: str, max_chars: int = 20_000) -> str:
    if not url.lower().startswith(("http://", "https://")):
        return "Error: only http(s) URLs are supported."

    try:
        with httpx.Client(
            follow_redirects=True,
            timeout=25.0,
            headers={"User-Agent": "Mozilla/5.0 (compatible; xingcha/0.1)"},
        ) as client:
            response = client.get(url)
    except httpx.HTTPError as exc:
        return f"Error: request failed: {type(exc).__name__}: {exc}"

    if response.status_code >= 400:
        return f"Error: HTTP {response.status_code} for {url}"

    content_type = response.headers.get("content-type", "").lower()
    text = response.text
    head = text[:500].lstrip().lower()
    if "html" in content_type or head.startswith("<!doctype") or head.startswith("<html"):
        text = _html_to_text(text)
    elif "json" in content_type:
        try:
            text = json.dumps(response.json(), ensure_ascii=False, indent=1)
        except ValueError:
            pass

    limit = max(1, min(int(max_chars), 200_000))
    body = text.strip()
    if not body:
        return f"(empty body, HTTP {response.status_code})"
    return cap(body, limit)
