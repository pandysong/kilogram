from __future__ import annotations

import asyncio
import json
import logging
import traceback
from collections.abc import Awaitable, Callable
from typing import Any, TypeVar

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, InputFile, Update
from telegram.constants import ParseMode
from telegram.error import BadRequest, NetworkError, RetryAfter, TimedOut
from telegram.ext import Application, ContextTypes

T = TypeVar("T")

from kilogram.notify_state import remember_notify_chat
from kilogram.paths import HTML_REPORT_PATH, JSON_REPORT_PATH
from kilogram.report_format import TELEGRAM_MAX_MESSAGE, build_in_chat_report_messages
from kilogram.tmux import run_after_user_command

logger = logging.getLogger(__name__)

DEBOUNCE_SEC = 0.5
POLL_INTERVAL_SEC = 0.3
CALLBACK_PREFIX = "kgopt:"
CAPTION_MAX = 1024
_TELEGRAM_SEND_ATTEMPTS = 5


async def _await_telegram(call: Callable[[], Awaitable[T]]) -> T:
    """Run a Telegram API call with backoff on rate limits and transient network errors."""
    delay = 0.0
    last: BaseException | None = None
    for attempt in range(_TELEGRAM_SEND_ATTEMPTS):
        if delay:
            await asyncio.sleep(delay)
            delay = 0.0
        try:
            return await call()
        except RetryAfter as e:
            delay = float(e.retry_after) + 0.25
            logger.warning(
                "Telegram rate limit (attempt %s/%s); sleeping %ss",
                attempt + 1,
                _TELEGRAM_SEND_ATTEMPTS,
                delay,
            )
            last = e
        except (TimedOut, NetworkError) as e:
            delay = min(3.0, 0.4 * (2**attempt))
            logger.warning(
                "Telegram network issue: %s (attempt %s/%s); retry in %ss",
                e,
                attempt + 1,
                _TELEGRAM_SEND_ATTEMPTS,
                delay,
            )
            last = e
    assert last is not None
    raise last


def _load_report() -> dict[str, Any] | None:
    if not JSON_REPORT_PATH.is_file():
        return None
    try:
        return json.loads(JSON_REPORT_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        logger.warning("Invalid JSON in %s", JSON_REPORT_PATH)
        return None


def _format_summary(report: dict[str, Any]) -> str:
    title = report.get("title") or "(no title)"
    message = report.get("message") or ""
    status = report.get("status") or ""
    rtype = report.get("type") or ""
    lines = [title, "", message]
    if status:
        lines.append(f"Status: {status}")
    if rtype:
        lines.append(f"Type: {rtype}")
    metrics = report.get("metrics")
    if isinstance(metrics, dict) and metrics:
        lines.extend(("", "Metrics:"))
        for k, v in metrics.items():
            lines.append(f"• {k}: {v}")
    return "\n".join(lines)


def _options_keyboard(options: list[str]) -> InlineKeyboardMarkup:
    row: list[InlineKeyboardButton] = []
    rows: list[list[InlineKeyboardButton]] = []
    for i, opt in enumerate(options):
        label = opt if len(opt) <= 60 else opt[:57] + "..."
        row.append(InlineKeyboardButton(label, callback_data=f"{CALLBACK_PREFIX}{i}"))
        if len(row) >= 3:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    return InlineKeyboardMarkup(rows)


def _dedupe_key(
    report: dict[str, Any] | None,
    html_mtime_ns: int,
    html_size: int,
    json_mtime_ns: int,
    json_size: int,
) -> str:
    """Include mtimes + sizes so HTML-only (or JSON-only) updates send when ``id`` is unchanged."""
    id_part = str(report["id"]) if report and report.get("id") else ""
    return f"id:{id_part}|h:{html_mtime_ns}:{html_size}|j:{json_mtime_ns}:{json_size}"


async def send_report_to_chat(bot, chat_id: int, app: Application) -> None:
    """Push report files to Telegram. Serialized with a lock so polling can stay responsive."""
    lock: asyncio.Lock = app.bot_data["_telegram_report_lock"]
    async with lock:
        report = _load_report()
        has_html = HTML_REPORT_PATH.is_file()
        has_json = JSON_REPORT_PATH.is_file()
        if not has_html and not report:
            return

        html_st = HTML_REPORT_PATH.stat() if has_html else None
        json_st = JSON_REPORT_PATH.stat() if has_json else None
        html_mtime_ns = html_st.st_mtime_ns if html_st else -1
        html_size = html_st.st_size if html_st else -1
        json_mtime_ns = json_st.st_mtime_ns if json_st else -1
        json_size = json_st.st_size if json_st else -1
        key = _dedupe_key(report, html_mtime_ns, html_size, json_mtime_ns, json_size)
        if key == app.bot_data.get("last_report_id"):
            logger.debug("Skipping duplicate report fingerprint %s", key)
            return

        options = report.get("options") if report else None
        opt_list: list[str] = [str(x) for x in options] if isinstance(options, list) else []
        keyboard = _options_keyboard(opt_list) if opt_list else None
        use_document = bool(app.bot_data.get("report_as_document")) and has_html

        if use_document:
            summary = _format_summary(report) if report else "Report updated (HTML only)."
            caption = (summary[:CAPTION_MAX]) if summary else None
            logger.info("Sending latest_report.html as document to chat %s", chat_id)
            html_bytes = await asyncio.to_thread(HTML_REPORT_PATH.read_bytes)

            async def _send_doc() -> None:
                await bot.send_document(
                    chat_id=chat_id,
                    document=InputFile(html_bytes, filename="latest_report.html"),
                    caption=caption,
                    reply_markup=keyboard,
                )

            await _await_telegram(_send_doc)
        else:

            def _build_chunks() -> list[str]:
                raw = None
                if has_html:
                    raw = HTML_REPORT_PATH.read_text(encoding="utf-8", errors="replace")
                return build_in_chat_report_messages(
                    report,
                    html_path=None,
                    html_raw=raw,
                )

            chunks = await asyncio.to_thread(_build_chunks)
            logger.info("Sending %s in-chat report message(s) to chat %s", len(chunks), chat_id)
            for i, body in enumerate(chunks):
                mk = keyboard if i == 0 else None

                async def _send_html(
                    bdy: str = body,
                    rep_mark: InlineKeyboardMarkup | None = mk,
                ) -> None:
                    await bot.send_message(
                        chat_id=chat_id,
                        text=bdy,
                        parse_mode=ParseMode.HTML,
                        disable_web_page_preview=True,
                        reply_markup=rep_mark,
                    )

                try:
                    await _await_telegram(_send_html)
                except BadRequest as e:
                    err = str(e).lower()
                    if "parse" not in err and "entities" not in err:
                        raise
                    logger.warning("Telegram HTML parse error, using plain text: %s", e)
                    plain = _format_summary(report) if report else body
                    if len(plain) > TELEGRAM_MAX_MESSAGE:
                        plain = plain[: TELEGRAM_MAX_MESSAGE - 2] + "…"

                    async def _send_plain(
                        txt: str = plain,
                        rep_mark: InlineKeyboardMarkup | None = mk,
                    ) -> None:
                        await bot.send_message(
                            chat_id=chat_id,
                            text=txt,
                            disable_web_page_preview=True,
                            reply_markup=rep_mark,
                        )

                    await _await_telegram(_send_plain)

        app.bot_data["last_report_id"] = key


def _chat_allowed(app: Application, chat_id: int) -> bool:
    allowed: set[int] | None = app.bot_data.get("allowed_chat_ids")
    if not allowed:
        return True
    return chat_id in allowed


async def watch_reports(app: Application, stop: asyncio.Event) -> None:
    stable_j = -1.0
    stable_h = -1.0
    while not stop.is_set():
        await asyncio.sleep(POLL_INTERVAL_SEC)
        chat_id = app.bot_data.get("notify_chat_id")
        if chat_id is None:
            continue

        j = JSON_REPORT_PATH.stat().st_mtime if JSON_REPORT_PATH.is_file() else -1.0
        h = HTML_REPORT_PATH.stat().st_mtime if HTML_REPORT_PATH.is_file() else -1.0
        if j == stable_j and h == stable_h:
            continue

        await asyncio.sleep(DEBOUNCE_SEC)
        if stop.is_set():
            break

        j2 = JSON_REPORT_PATH.stat().st_mtime if JSON_REPORT_PATH.is_file() else -1.0
        h2 = HTML_REPORT_PATH.stat().st_mtime if HTML_REPORT_PATH.is_file() else -1.0
        if j2 != j or h2 != h:
            continue

        try:
            await send_report_to_chat(app.bot, chat_id, app)
        except Exception:
            logger.exception("Failed to push report to Telegram")
        stable_j, stable_h = j2, h2


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    app = context.application
    assert update.effective_chat
    chat_id = update.effective_chat.id
    if not _chat_allowed(app, chat_id):
        await update.effective_message.reply_text("Unauthorized.")
        return
    app.bot_data["notify_chat_id"] = chat_id
    remember_notify_chat(app, chat_id)
    await update.effective_message.reply_text(
        "Kilogram active. Reports from ~/.kilogram will appear here. "
        "Send text to inject a tmux command, or use inline buttons when shown."
    )
    try:
        await send_report_to_chat(app.bot, chat_id, app)
    except Exception:
        logger.exception("Could not send current report on /start")


async def on_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    app = context.application
    query = update.callback_query
    assert query
    await query.answer()
    assert query.data
    assert update.effective_chat
    chat_id = update.effective_chat.id
    if not _chat_allowed(app, chat_id):
        return
    if app.bot_data.get("notify_chat_id") is None:
        app.bot_data["notify_chat_id"] = chat_id
    remember_notify_chat(app, chat_id)
    if not query.data.startswith(CALLBACK_PREFIX):
        return
    idx_s = query.data[len(CALLBACK_PREFIX) :]
    try:
        idx = int(idx_s)
    except ValueError:
        return
    report = _load_report()
    opts = report.get("options") if report else None
    if not isinstance(opts, list) or idx < 0 or idx >= len(opts):
        await query.edit_message_reply_markup(reply_markup=None)
        return
    command = str(opts[idx])
    pane = app.bot_data["pane"]
    loop = asyncio.get_running_loop()

    def _run() -> None:
        run_after_user_command(pane, command)

    await loop.run_in_executor(None, _run)


async def on_application_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    err = context.error
    if isinstance(err, BaseException):
        tb = "".join(traceback.format_exception(type(err), err, err.__traceback__))
        logger.error("Unhandled bot error (update=%s):\n%s", update, tb.rstrip())


async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    app = context.application
    assert update.effective_chat
    assert update.message and update.message.text
    if not _chat_allowed(app, update.effective_chat.id):
        await update.message.reply_text("Unauthorized.")
        return
    logger.debug(
        "Incoming text from chat=%s len=%s",
        update.effective_chat.id,
        len(update.message.text),
    )
    chat_id = update.effective_chat.id
    if app.bot_data.get("notify_chat_id") is None:
        app.bot_data["notify_chat_id"] = chat_id
    remember_notify_chat(app, chat_id)
    pane = app.bot_data["pane"]
    text = update.message.text.strip()
    if not text:
        return
    loop = asyncio.get_running_loop()

    def _run() -> None:
        run_after_user_command(pane, text)

    await loop.run_in_executor(None, _run)
    await update.message.reply_text(f"Sent to tmux pane {pane}")


async def _startup_telegram_notify(application: Application) -> None:
    targets: set[int] = application.bot_data.get("startup_notify_chat_ids") or set()
    if not targets:
        logger.info(
            "Startup Telegram message skipped: no chat id yet. "
            "Say /start to the bot once (id is saved to ~/.kilogram/notify_chat_id), "
            "or pass --allow-chat / set KILOGRAM_NOTIFY_CHAT_ID.",
        )
        return
    await asyncio.sleep(0.5)
    pane = application.bot_data.get("pane", "?")
    version = application.bot_data.get("version", "?")
    text = (
        f"Kilogram {version} started.\n"
        f"tmux pane: {pane}\n"
        "Watching ~/.kilogram for report updates."
    )
    for chat_id in sorted(targets):
        try:
            await application.bot.send_message(chat_id=chat_id, text=text)
            if application.bot_data.get("notify_chat_id") is None:
                application.bot_data["notify_chat_id"] = chat_id
            remember_notify_chat(application, chat_id)
        except Exception:
            logger.exception("Startup Telegram notify failed for chat_id=%s", chat_id)


async def post_init(application: Application) -> None:
    application.bot_data["_kilogram_loop"] = asyncio.get_running_loop()
    application.bot_data["_telegram_report_lock"] = asyncio.Lock()
    stop = asyncio.Event()
    application.bot_data["watcher_stop"] = stop
    asyncio.create_task(watch_reports(application, stop))
    asyncio.create_task(_startup_telegram_notify(application))


async def post_shutdown(application: Application) -> None:
    stop = application.bot_data.get("watcher_stop")
    if isinstance(stop, asyncio.Event):
        stop.set()
