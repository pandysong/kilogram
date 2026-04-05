# Kilogram

Kilogram wires together **tmux**, an **agent CLI** (e.g. Kilo) running in a tmux pane, and a **Telegram bot**. From Telegram you can **drive the agent** (typed commands or inline choices) and **read results**—status, metrics, and HTML/JSON reports—while a **long-running task** keeps going in tmux without you staying at that terminal.

**Mechanics:** a small Python process watches `~/.kilogram/latest_report.{json,html}` and posts updates to Telegram (in-chat formatted text by default; optional file upload). Outbound messages are injected into the pane with `tmux send-keys`; a follow-up skill refresh keeps the report loop alive.

## Prerequisites

- **tmux** (3.2 or newer recommended so `send-keys -l` works reliably)
- **Python** 3.10+
- A **Telegram bot token** from [BotFather](https://t.me/BotFather)

## Finding your tmux pane id

tmux panes are addressed with ids like `%0`, `%1`, … (session-wide). Use the tmux CLI from any terminal.

**List panes in the current window with ids and titles:**

```bash
tmux list-panes -F '#{pane_id} #{pane_current_path} #{pane_title}'
```

**List every pane in every window (longer output):**

```bash
tmux list-panes -a -F '#{session_name}:#{window_index}.#{pane_index} #{pane_id} #{pane_title}'
```

**See the target style for the active pane (often matches what `send-keys -t` expects):**

```bash
tmux display-message -p '#{pane_id}'
```

Copy the value that looks like `%0` or `%1` and pass it to `kilogram --pane`.

If you use multiple sessions, pick the pane that actually runs Kilo (same session/window you care about). You can also target by name, e.g. `-t mysession:0.1`; see `man tmux` under **TARGETS**.

## Install

### Option A: Conda (recommended for this repo)

Uses the `pandy` environment defined in `environment.yml`:

```bash
cd /path/to/kilogram
conda env create -f environment.yml
# If the env already exists and you only want to refresh dependencies:
# conda env update -f environment.yml --prune

conda activate pandy
```

This installs the package in editable mode (`pip install -e .`) so the `kilogram` command is on your `PATH`.

### Option B: venv + pip

```bash
cd /path/to/kilogram
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e .
```

## Run

Set a token (or pass `--token`), choose the pane you found above, and optionally lock the bot to your Telegram user id (recommended).

```bash
conda activate pandy   # if using conda

export KILOGRAM_BOT_TOKEN="123456:ABC..."   # or use --token

kilogram --pane %1 \
  --token "$KILOGRAM_BOT_TOKEN" \
  --allow-chat YOUR_TELEGRAM_NUMERIC_USER_ID
```

**Finding your Telegram user id** (the number for `--allow-chat`):

- Open [@userinfobot](https://t.me/userinfobot) or [@getidsbot](https://t.me/getidsbot) in Telegram and tap **Start**; the reply includes your numeric id.
- In private chats with a bot, that id is usually the same as the chat id (`update.effective_user.id` in the Bot API).

**Useful flags and environment variables:**

| Item | Flag | Environment variable |
|------|------|----------------------|
| tmux pane | `--pane` | `KILOGRAM_PANE` (default in code is `%1`) |
| Bot token | `--token` | `KILOGRAM_BOT_TOKEN` or `TELEGRAM_BOT_TOKEN` |
| Allowed users | `--allow-chat` (repeatable) | — |
| Startup notify (optional extra chats) | — | `KILOGRAM_NOTIFY_CHAT_ID` (one id or comma-separated list) |
| Attach HTML file instead of in-chat body | `--report-as-document` | `KILOGRAM_REPORT_AS_DOCUMENT=1` |

**On launch**, Kilogram sends a short “started” message to every chat in `--allow-chat`, every id in `KILOGRAM_NOTIFY_CHAT_ID`, and—after the first time you interact—the saved id in **`~/.kilogram/notify_chat_id`** (written when you `/start`, reply with text, or tap an inline button). The first successful send also selects that chat for the file watcher if none was set yet.

**First run:** Telegram does not let a bot message you until you have opened a chat with it. Run Kilogram, say **`/start`** once; your id is saved and the **next** time you launch Kilogram you will get the startup message even if you pass no `--allow-chat`.

**In Telegram:** you can still send `/start` for the welcome text and an immediate view of the current report. By default, Kilogram sends **one or more messages** with `latest_report.json` rendered as **bold / code** Telegram HTML, plus visible text extracted from `latest_report.html` inside a `<pre>` block (Telegram cannot render arbitrary HTML/CSS—the full file is flattened to readable text). For the old behavior (upload `.html` as a **file**), use **`--report-as-document`** or set **`KILOGRAM_REPORT_AS_DOCUMENT=1`**. Long reports may be split across messages (Telegram’s limit is 4096 characters per message).

Report file changes are debounced and pushed to the active notify chat; text messages and inline option buttons are sent to the tmux pane together with **`run_skill structured_report` in the same multiline input** (Shift+Enter after your text, then the skill line, then one Enter to submit). A message with **several lines** uses **Shift+Enter** between your lines as well; plain Enter would run a line as a separate command in Kilo.

```bash
kilogram --help
kilogram --version
```

Use `--verbose` for debug logging.

While Kilogram is running in a terminal, type **`q`** (or `quit` / `exit`) **then Enter** in that same terminal to stop gracefully (in addition to Ctrl+C).

## Install `structured_report` into your CLI (Kilo, Cursor, Claude, …)

The Python package ships a bundled skill (same content as **`SKILL.md`** / `kilogram/structured_report_bundled.md`). Install it to each tool’s skills directory with:

```bash
kilogram --list-skill-targets                    # show resolved paths on this OS
kilogram --install-skill kilocode              # → ~/.kilocode/skills/structured_report/SKILL.md
kilogram --install-skill kilo                  # alias for kilocode
kilogram --install-skill cursor claude         # several targets
kilogram --install-skill all                   # every known target
kilogram --install-skill kilocode --install-dry-run
```

**Targets:** `kilocode`, `cursor`, `claude` (aliases: `kilo`, `cc`, `claude-code`), `antigravity`, `trae`, plus `all`.

**Kilo Code** installs to **`~/.kilocode/skills/structured_report/SKILL.md`** (same path on macOS, Linux, Windows under the user home). Other tools follow common patterns (e.g. **`~/.cursor/skills/structured_report.md`**); on macOS, Antigravity/Trae use **`~/Library/Application Support/…/skills/`**; on Linux, **`~/.config/…/skills/`**; on Windows, **`%APPDATA%\…\skills\`**). Verify in your app, or **override**:

```bash
export KILOGRAM_SKILL_PATH_KILOCODE=/your/path/SKILL.md
kilogram --install-skill kilocode
```

Env vars: `KILOGRAM_SKILL_PATH_KILOCODE`, `KILOGRAM_SKILL_PATH_KILO` (legacy, same as KILOCODE), `KILOGRAM_SKILL_PATH_CURSOR`, `KILOGRAM_SKILL_PATH_CLAUDE`, `KILOGRAM_SKILL_PATH_ANTIGRAVITY`, `KILOGRAM_SKILL_PATH_TRAE`.

### HTML report missing in Telegram?

Kilogram sends **`~/.kilogram/latest_report.html`** as the rich document; **`latest_report.json`** drives captions and buttons. The **skill** must **write both files** each time (see `SKILL.md`). If you only see text and no HTML attachment, Kilo is likely skipping HTML—**re-install the skill** (`kilogram --install-skill kilocode`) and ensure the installed skill’s steps include generating a full HTML page, not only JSON.

### Bot stops answering after a report?

Only one process may poll **getUpdates** per bot token (Telegram returns **409 Conflict** if two runners exist). Run a **single** Kilogram instance. The app uses **concurrent updates**, a **larger HTTP pool for long-poll `getUpdates`** (PTB’s default pool size is 1—easy to starve when sending documents), offloads reading `latest_report.html`, and retries on **rate limits / timeouts**. If issues persist, run with **`--verbose`** and check logs for errors.

## Project layout

- `kilogram/` — CLI, file watcher, Telegram handlers, tmux integration
- `plan.md` — system design
- `SKILL.md` — human-editable skill spec (keep in sync with `kilogram/structured_report_bundled.md` for releases)
