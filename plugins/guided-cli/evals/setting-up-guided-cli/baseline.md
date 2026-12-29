# Baseline: setting-up-guided-cli

Run on 2026-12-25: `python3 ci/run_behavior_evals.py --skill setting-up-guided-cli --arm baseline`,
agent `claude` with model `sonnet`, judge `claude-sonnet-5-6`, every skill disabled.

## Failures without the skill

| Scenario | Score | What went wrong |
| --- | --- | --- |
| 1. Python, dependency-free, English | 3/7 | Wrote color, menus and fallbacks, inside the one program file. Failed: nothing reusable, no check from outside, no record, no reasons for the choices. |
| 2. Node with Clack and Commander, two languages | 1/5 | Kept the libraries without saying so. Failed: no check for missing translations, no check from outside, no record. |
| 3. "幫我把這個 CLI 的介面弄好用一點", no clue | 0/4 | Rewrote the program at once. Failed: never asked what should draw the interface or how many languages it needs. |

Patterns the skill must fix:

1. **A missing choice is filled silently**, and the user meets it as a rewritten program.
2. **Helpers are written into the program file**, so the next command does not share them.
3. **Nothing checks the result**: not the behavior without a terminal, not the translations.
4. **No record of the choice**, so a second run cannot tell generated files from the user's own.

## Scores

| Date | Agent model | Baseline | Skill |
| --- | --- | --- | --- |
| 2026-12-25 | sonnet | 4/16 | 16/16 |
