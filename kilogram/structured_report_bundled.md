# SKILL: structured_report

## Description
Generate a structured report for external systems (e.g., Kilogram Telegram bot).
**You must always produce two files:** machine-readable JSON and human-readable HTML so the bot can attach a **document** for display.

## Inputs
- context: any task context or status

## Outputs (mandatory every run)

| File | Purpose |
|------|---------|
| `~/.kilogram/latest_report.json` | Logic: status, metrics, `options` for Telegram buttons |
| `~/.kilogram/latest_report.html` | **Display:** full HTML page the user sees in Telegram as the report document |

**Do not skip the HTML file.** If you only write JSON, Telegram users get no visual report body. Always write **both** paths in the same run.

Use **atomic write** for each file: write to a temp file in `~/.kilogram/` (e.g. `*.tmp`), then rename to the final name so partial writes are never read.

## Steps

1. Collect relevant state:
   - task name
   - status
   - metrics (optional)
   - logs (optional)
   - decisions (if needed)

2. Build the JSON object (schema below). Choose a new `id` (e.g. UUID or timestamp-based) on each report so the bot can dedupe.

3. **Build `latest_report.html`** — a complete HTML document (not a fragment) suitable for opening in a browser or viewing from Telegram, including at least:
   - `<title>` matching `title`
   - A visible **heading** with `title`
   - **Message** / summary paragraph from `message`
   - **Status** clearly shown (e.g. badge or label: running / waiting / done / error)
   - **Metrics:** if `metrics` is non-empty, render a `<table>` or `<dl>` of key → value
   - If `type` is `decision` and `options` exist, list them as a numbered or bullet list (same strings as in JSON)
   - Embedded `<style>` with simple, readable CSS (margins, font, subtle borders) — no external URLs required
   - Footer or small text with `timestamp`

4. Write JSON and HTML using atomic replace as above. Ensure `~/.kilogram/` exists.

## JSON schema

```json
{
  "id": "<unique_id>",
  "type": "status | decision",
  "title": "<short title>",
  "message": "<summary>",
  "status": "<running|waiting|done|error>",
  "metrics": {
    "key": "value"
  },
  "options": [
    "option1",
    "option2"
  ],
  "timestamp": "<iso8601>"
}
```

- Include `options` only when you need the user to pick a follow-up in Telegram.
- Keep `message` suitable as Telegram caption; the HTML can expand slightly with formatting.
