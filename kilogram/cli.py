from __future__ import annotations

import argparse
import logging
import os
import sys
import threading

from telegram import Update
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, MessageHandler, filters

from kilogram import __version__, bridge, skill_install
from kilogram.notify_state import read_saved_notify_chat_id

_QUIT_TOKENS = frozenset({"q", "quit", "exit"})

# PTB defaults: getUpdates uses connection_pool_size=1 and pool_timeout=1s, so long-poll +
# concurrent sends can exhaust the pool ("All connections in the connection pool are occupied").
_GET_UPDATES_POOL = 16
_GET_UPDATES_POOL_TIMEOUT = 60.0
_BOT_POOL_TIMEOUT = 30.0


def _stop_kilogram_from_stdin_thread(application: Application) -> None:
    """Stop ``run_polling`` from a background thread (``stop_running`` needs the main loop)."""
    loop = application.bot_data.get("_kilogram_loop")
    if loop is not None and loop.is_running():
        loop.call_soon_threadsafe(loop.stop)
        return
    application.stop_running()


def _spawn_stdin_quit_watcher(application: Application) -> None:
    def _run() -> None:
        try:
            for line in sys.stdin:
                if line.strip().lower() in _QUIT_TOKENS:
                    logging.info("Stopping (you typed %r in this terminal)", line.strip())
                    _stop_kilogram_from_stdin_thread(application)
                    break
        except Exception:
            logging.debug("stdin quit watcher ended", exc_info=True)

    threading.Thread(target=_run, name="kilogram-stdin-quit", daemon=True).start()


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Watch ~/.kilogram reports and bridge Telegram ↔ tmux Kilo.",
    )
    p.add_argument(
        "--pane",
        default=os.environ.get("KILOGRAM_PANE", "%1"),
        help="tmux target pane (default: %%1 or $KILOGRAM_PANE)",
    )
    p.add_argument(
        "--token",
        default=os.environ.get("KILOGRAM_BOT_TOKEN") or os.environ.get("TELEGRAM_BOT_TOKEN"),
        help="Telegram bot token ($KILOGRAM_BOT_TOKEN)",
    )
    p.add_argument(
        "--allow-chat",
        action="append",
        type=int,
        default=[],
        metavar="TELEGRAM_USER_ID",
        help="Restrict handling to these chat/user IDs (repeatable). "
        "If omitted, any user can use the bot (not recommended).",
    )
    p.add_argument(
        "--verbose",
        action="store_true",
        help="Debug logging",
    )
    p.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    p.add_argument(
        "--install-skill",
        nargs="+",
        metavar="TARGET",
        help="Copy bundled structured_report skill to tool path(s). "
        "Targets: kilocode, cursor, claude, antigravity, trae, all; "
        "aliases: kilo→kilocode, cc, claude-code. See --list-skill-targets. "
        "Override with env KILOGRAM_SKILL_PATH_<TARGET>.",
    )
    p.add_argument(
        "--list-skill-targets",
        action="store_true",
        help="Print resolved install paths for each known target, then exit.",
    )
    p.add_argument(
        "--install-dry-run",
        action="store_true",
        help="With --install-skill, print destinations only, do not write files.",
    )
    p.add_argument(
        "--report-as-document",
        action="store_true",
        help="Send latest_report.html as a downloadable file (default: show report in chat as text/HTML).",
    )
    return p


def main(argv: list[str] | None = None) -> None:
    args = _build_parser().parse_args(argv)
    if args.list_skill_targets:
        skill_install.print_target_table()
        return
    if args.install_skill:
        logging.basicConfig(
            level=logging.DEBUG if args.verbose else logging.INFO,
            format="%(levelname)s %(name)s %(message)s",
        )
        raise SystemExit(skill_install.run_install(targets=args.install_skill, dry_run=args.install_dry_run))

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s %(name)s %(message)s",
    )
    if not args.token:
        logging.error("Missing bot token: pass --token or set KILOGRAM_BOT_TOKEN")
        sys.exit(2)

    allowed = set(args.allow_chat) if args.allow_chat else None

    startup_notify: set[int] = set()
    if allowed:
        startup_notify.update(allowed)
    raw_notify = os.environ.get("KILOGRAM_NOTIFY_CHAT_ID", "")
    if raw_notify:
        for part in raw_notify.replace(" ", "").split(","):
            if not part:
                continue
            try:
                startup_notify.add(int(part))
            except ValueError:
                logging.warning("Invalid KILOGRAM_NOTIFY_CHAT_ID segment: %r", part)

    saved = read_saved_notify_chat_id()
    if saved is not None and (allowed is None or saved in allowed):
        startup_notify.add(saved)

    report_as_document = args.report_as_document or os.environ.get(
        "KILOGRAM_REPORT_AS_DOCUMENT", ""
    ).lower() in ("1", "true", "yes")

    application = (
        Application.builder()
        .token(args.token)
        .concurrent_updates(True)
        .get_updates_connection_pool_size(_GET_UPDATES_POOL)
        .get_updates_pool_timeout(_GET_UPDATES_POOL_TIMEOUT)
        .pool_timeout(_BOT_POOL_TIMEOUT)
        .post_init(bridge.post_init)
        .post_shutdown(bridge.post_shutdown)
        .build()
    )
    application.bot_data["pane"] = args.pane
    application.bot_data["allowed_chat_ids"] = allowed
    application.bot_data["notify_chat_id"] = None
    application.bot_data["last_report_id"] = None
    application.bot_data["startup_notify_chat_ids"] = startup_notify
    application.bot_data["version"] = __version__
    application.bot_data["report_as_document"] = report_as_document

    application.add_handler(CommandHandler("start", bridge.cmd_start))
    application.add_handler(CallbackQueryHandler(bridge.on_callback))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, bridge.on_text))
    application.add_error_handler(bridge.on_application_error)

    logging.info("Kilogram started; tmux pane %s", args.pane)
    logging.info("Type q (or quit / exit) then Enter in this terminal to stop")
    _spawn_stdin_quit_watcher(application)
    application.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
