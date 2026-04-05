from __future__ import annotations

import re
from html import escape
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

# https://core.telegram.org/bots/api#html-style
TELEGRAM_MAX_MESSAGE = 4096
_HTML_BODY_MAX = 3500


class _VisibleHTMLText(HTMLParser):
    """Strip tags to readable plain text (scripts/styles skipped)."""

    def __init__(self) -> None:
        super().__init__()
        self._parts: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("script", "style", "noscript"):
            self._skip_depth += 1
            return
        if tag in ("br",):
            self._parts.append("\n")
        elif tag in (
            "p",
            "div",
            "tr",
            "h1",
            "h2",
            "h3",
            "h4",
            "h5",
            "h6",
            "li",
            "title",
            "section",
            "article",
        ):
            if self._parts and not str(self._parts[-1]).endswith("\n"):
                self._parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style", "noscript"):
            self._skip_depth = max(0, self._skip_depth - 1)
            return
        if tag in ("p", "div", "tr", "table", "h1", "h2", "h3", "h4", "h5", "h6", "li", "title", "section", "article"):
            self._parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip_depth:
            return
        if data.strip():
            self._parts.append(data)

    def plain(self) -> str:
        raw = "".join(self._parts)
        return re.sub(r"\n{3,}", "\n\n", raw).strip()


def html_file_to_plain_text(html: str) -> str:
    p = _VisibleHTMLText()
    p.feed(html)
    p.close()
    return p.plain()


def json_report_to_telegram_html(report: dict[str, Any]) -> str:
    """Subset valid for parse_mode=HTML."""
    lines: list[str] = []
    lines.append(f"<b>{escape(str(report.get('title', '(no title)')))}</b>")
    msg = report.get("message")
    if msg:
        lines.append(escape(str(msg)))
    st = report.get("status")
    if st:
        lines.append(f"Status: <b>{escape(str(st))}</b>")
    rtype = report.get("type")
    if rtype:
        lines.append(f"Type: <i>{escape(str(rtype))}</i>")
    metrics = report.get("metrics")
    if isinstance(metrics, dict) and metrics:
        lines.append("")
        lines.append("<b>Metrics</b>")
        for k, v in metrics.items():
            lines.append(f"• {escape(str(k))}: <code>{escape(str(v))}</code>")
    ts = report.get("timestamp")
    if ts:
        lines.append(f"\n<i>{escape(str(ts))}</i>")
    opts = report.get("options")
    if isinstance(opts, list) and opts:
        lines.append("")
        lines.append("<b>Options</b>")
        for i, o in enumerate(opts, start=1):
            lines.append(f"{i}. {escape(str(o))}")
    return "\n".join(lines)


def _chunk_plain_for_pre(text: str, max_inner: int) -> list[str]:
    return [text[i : i + max_inner] for i in range(0, len(text), max_inner)]


def build_in_chat_report_messages(
    report: dict[str, Any] | None,
    *,
    html_path: Path | None,
    html_raw: str | None = None,
) -> list[str]:
    """
    Message bodies (each ≤4096) as Telegram HTML.
    Telegram cannot render arbitrary HTML; we format JSON and show visible text from the HTML file.
    """
    head = json_report_to_telegram_html(report) if report else ""
    body_plain = ""
    if html_raw is not None:
        body_plain = html_file_to_plain_text(html_raw)
    elif html_path is not None and html_path.is_file():
        body_plain = html_file_to_plain_text(html_path.read_text(encoding="utf-8", errors="replace"))
    if body_plain and len(body_plain) > _HTML_BODY_MAX:
        body_plain = body_plain[: _HTML_BODY_MAX - 1] + "…"

    tail = f"<i>From HTML report</i>\n<pre>{escape(body_plain)}</pre>" if body_plain else ""

    if not head and not tail:
        return ["<i>(empty report)</i>"]

    if head and tail:
        merged = f"{head}\n\n{tail}"
        if len(merged) <= TELEGRAM_MAX_MESSAGE:
            return [merged]
        msgs = [head]
        inner = TELEGRAM_MAX_MESSAGE - len("<pre></pre>") - 10
        for part in _chunk_plain_for_pre(body_plain, max(inner, 500)):
            msgs.append(f"<pre>{escape(part)}</pre>")
        return msgs

    single = head or tail
    if len(single) <= TELEGRAM_MAX_MESSAGE:
        return [single]
    if head and len(head) > TELEGRAM_MAX_MESSAGE:
        return [head[: TELEGRAM_MAX_MESSAGE - 10] + "\n<i>…</i>"]
    inner = TELEGRAM_MAX_MESSAGE - 20
    pre_parts = _chunk_plain_for_pre(body_plain or "", max(inner, 500))
    if not pre_parts:
        return ["<i>(empty report)</i>"]
    return [f"<pre>{escape(p)}</pre>" for p in pre_parts]
