# SKILL: structured_report

## Description
Generate a structured HTML summary of command execution results for display.

## Inputs
- commands: list of commands executed
- results: stdout, stderr, exit_code for each command
- context: optional task context

## Outputs
- HTML → ~/.kilogram/latest_report.html (command execution summary)
- JSON → ~/.kilogram/latest_report.json (only when user input/selection needed)

## Steps

1. Collect command execution results:
   - command name
   - stdout
   - stderr
   - exit_code
   - execution timestamp

2. Generate HTML summary with:
   - Executive summary (success/failure count)
   - Command details table
   - Output previews
   - Status indicators

3. HTML Structure:
```html
<!DOCTYPE html>
<html>
<head>
  <title>Command Execution Summary</title>
  <style>...</style>
</head>
<body>
  <h1>Command Execution Summary</h1>
  <summary>Success: X | Failed: Y | Total: Z</summary>
  <commands>
    <command>
      <name>...</name>
      <status>success|failed</status>
      <output>...</output>
    </command>
  </commands>
  <timestamp>...</timestamp>
</body>
</html>
```
