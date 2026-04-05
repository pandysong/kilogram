from __future__ import annotations

import logging
import subprocess
import threading
import time

logger = logging.getLogger(__name__)

SKILL_TRIGGER = "run_skill structured_report"
_tmux_lock = threading.Lock()

# Line break inside one multiline Kilo / CLI input (plain Enter would submit a line).
TMUX_SOFT_NEWLINE = "S-Enter"


def _tmux_send_shift_enter(pane: str) -> None:
    subprocess.run(
        ["tmux", "send-keys", "-t", pane, TMUX_SOFT_NEWLINE],
        capture_output=True,
        text=True,
        check=False,
    )


def _tmux_send_one_line(pane: str, text: str, *, send_enter: bool) -> None:
    """Send a single line with no embedded newlines; optional Enter."""
    result = subprocess.run(
        ["tmux", "send-keys", "-l", "-t", pane, text],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        logger.debug("tmux send-keys -l failed, falling back: %s", result.stderr)
        _tmux_send_chars_single_line(pane, text)
    if send_enter:
        subprocess.run(
            ["tmux", "send-keys", "-t", pane, "Enter"],
            capture_output=True,
            text=True,
            check=False,
        )


def _tmux_send_chars_single_line(pane: str, text: str) -> None:
    args: list[str] = ["tmux", "send-keys", "-t", pane]
    for ch in text:
        if ch == " ":
            args.append("Space")
        elif ch in ("\n", "\r"):
            args.append("C-m")
        else:
            args.append(ch)
    subprocess.run(args, capture_output=True, text=True, check=False)


def tmux_send_line(pane: str, text: str, *, send_enter: bool = True) -> None:
    """Send text to tmux. Newlines in ``text`` become **Shift+Enter** (soft newline).

    Kilo treats a plain Enter as “run this line”; Shift+Enter continues the same input.
    A final plain Enter submits the whole block (when ``send_enter`` is true).
    """
    parts = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if parts == [""]:
        if send_enter:
            subprocess.run(
                ["tmux", "send-keys", "-t", pane, "Enter"],
                capture_output=True,
                text=True,
                check=False,
            )
        return
    gap = 0.02 if len(parts) > 1 else 0.0
    for i, part in enumerate(parts):
        if i > 0:
            _tmux_send_shift_enter(pane)
            if gap:
                time.sleep(gap)
        if part != "":
            _tmux_send_one_line(pane, part, send_enter=False)
    if send_enter:
        subprocess.run(
            ["tmux", "send-keys", "-t", pane, "Enter"],
            capture_output=True,
            text=True,
            check=False,
        )


def run_after_user_command(
    pane: str,
    command: str,
    *,
    delay_sec: float = 0.05,
    skill_trigger: str = SKILL_TRIGGER,
) -> None:
    """Send user input and ``skill_trigger`` as **one** multiline block, then one Enter.

    User lines use Shift+Enter between them; after the last user line we add another
    Shift+Enter, append the skill line, and submit with plain Enter so Kilo does not
    treat the skill as a second command.
    """
    with _tmux_lock:
        body = command.replace("\r\n", "\n").replace("\r", "\n").strip()
        if body:
            tmux_send_line(pane, command, send_enter=False)
            if delay_sec:
                time.sleep(delay_sec)
            _tmux_send_shift_enter(pane)
            time.sleep(0.02)
        elif delay_sec:
            time.sleep(delay_sec)
        tmux_send_line(pane, skill_trigger, send_enter=True)
