from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from kilogram.paths import KILOGRAM_DIR, SAVED_NOTIFY_CHAT_PATH

if TYPE_CHECKING:
    from telegram.ext import Application

logger = logging.getLogger(__name__)


def read_saved_notify_chat_id() -> int | None:
    """Last chat id we notified, written after /start or a successful startup message."""
    if not SAVED_NOTIFY_CHAT_PATH.is_file():
        return None
    try:
        line = SAVED_NOTIFY_CHAT_PATH.read_text(encoding="utf-8").strip().splitlines()[0].strip()
        return int(line)
    except (OSError, ValueError, IndexError) as e:
        logger.debug("Could not read %s: %s", SAVED_NOTIFY_CHAT_PATH, e)
        return None


def write_saved_notify_chat_id(chat_id: int) -> None:
    KILOGRAM_DIR.mkdir(parents=True, exist_ok=True)
    tmp = SAVED_NOTIFY_CHAT_PATH.with_suffix(".notify.tmp")
    tmp.write_text(f"{chat_id}\n", encoding="utf-8")
    tmp.replace(SAVED_NOTIFY_CHAT_PATH)


def remember_notify_chat(app: Application, chat_id: int) -> None:
    """Persist chat id for future startup pings if policy allows this chat."""
    allowed: set[int] | None = app.bot_data.get("allowed_chat_ids")
    if allowed is not None and chat_id not in allowed:
        return
    try:
        write_saved_notify_chat_id(chat_id)
    except OSError:
        logger.exception("Could not write %s", SAVED_NOTIFY_CHAT_PATH)
