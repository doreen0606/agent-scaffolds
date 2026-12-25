# Changelog

## 0.1.0

- The `designing-guided-clis` skill: rules for next steps, errors, questions, color, command names and translations, with screens to copy and a table of terminal pitfalls.
- The `setting-up-guided-cli` skill generates `terminal_kit/`, a Python package without dependencies, or keeps the terminal library the project has.
- `tools/audit_cli.py` checks any CLI from outside: help, unknown options, closed input, pipes, `NO_COLOR` and width.
- `language=catalog` adds one message file per language and `tools/check_messages.py`.
