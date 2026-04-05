# Kilogram System Plan

## Overview

This document describes a system that enables bidirectional interaction between a running Kilo CLI session and Telegram using:

* SKILL.md for structured output
* tmux for session control
* A Python CLI tool for bridging

The system provides:

* Structured reporting (JSON + HTML)
* Telegram-based visualization
* Interactive command input via buttons or text

---

## Architecture

```
Kilo CLI (inside tmux)
        ↓
   SKILL.md execution
        ↓
   .kilogram/latest_report.json/html
        ↓
   Python watcher CLI
        ↓
   Telegram Bot
        ↓
   User interaction
        ↓
   Python CLI → tmux send-keys → Kilo
        ↓
   Trigger SKILL again
```

---

## File Structure

```
.kilogram/
  ├── latest_report.json
  └── latest_report.html
```

---

## SKILL.md Design

### Purpose

Generate structured output for external consumption.

### Output Files

* JSON: ~/.kilogram/latest_report.json
* HTML: ~/.kilogram/latest_report.html

### JSON Schema

```
{
  "id": "<unique_id>",
  "type": "status | decision",
  "title": "<title>",
  "message": "<summary>",
  "status": "running|waiting|done|error",
  "metrics": {
    "key": "value"
  },
  "options": ["opt1", "opt2"],
  "timestamp": "<iso8601>"
}
```

### Behavior

* Always overwrite output files
* Include `options` only when user input is required
* Use atomic write (temp file → rename)

---

## Python CLI Tool

### Launch

```
kilogram --pane %1 --token <BOT_TOKEN>
```

### Responsibilities

#### 1. File Watching

* Monitor JSON and HTML files
* Detect modification via timestamp
* Debounce rapid updates

#### 2. Telegram Output

| Condition        | Action              |
| ---------------- | ------------------- |
| HTML exists      | send as document    |
| JSON exists      | parse and display   |
| JSON has options | show inline buttons |
| no options       | send text summary   |

#### 3. User Input Handling

* Button click → mapped to command
* Text input → raw command

#### 4. tmux Command Injection

```
tmux send-keys -t <pane> "<command>" Enter
```

#### 5. Auto Feedback Loop

After any command:

```
tmux send-keys -t <pane> "run_skill structured_report" Enter
```

---

## Telegram Interaction

### Display Modes

#### 1. Status Mode

* Show message and metrics

#### 2. Decision Mode

* Show inline buttons

Example:

```
Training unstable. Adjust?
[reduce_lr]
[keep]
[abort]
```

---

## Interaction Flow

1. Kilo runs SKILL
2. JSON/HTML updated
3. Python CLI detects change
4. Telegram message sent
5. User selects option or types command
6. Python sends command to tmux
7. Kilo executes command
8. SKILL triggered again

---

## Key Design Principles

### Separation of Concerns

* JSON → logic
* HTML → presentation
* tmux → control

### Stateless Communication

* Always overwrite files
* Avoid incremental logs

### Fixed Paths

* Simplifies watcher logic

---

## Edge Cases & Solutions

### Partial File Write

* Use atomic rename

### Rapid Updates

* Add debounce (e.g., 500ms)

### Duplicate Messages

* Track last JSON `id`

### tmux Race Conditions

* Queue commands
* Add slight delay

---

## Security

* Restrict Telegram user ID
* Avoid executing arbitrary commands blindly
* Optionally whitelist commands

---

## Future Enhancements

* Multi-pane support
* Streaming updates instead of polling
* Web dashboard integration
* Rich HTML (charts, logs)
* Session isolation for multiple users

---

## Summary

This system enables a clean and extensible loop:

```
Kilo → SKILL → JSON/HTML → Telegram → User → tmux → Kilo
```

It avoids modifying Kilo internals while enabling powerful remote interaction and visualization.
