# Baseline: designing-guided-clis

Run on 2026-12-25: `python3 ci/run_behavior_evals.py --skill designing-guided-clis --arm baseline`,
agent `claude` with model `sonnet`, judge `claude-sonnet-5-6`, every skill disabled.

## Failures without the skill

| Scenario | Score | What went wrong |
| --- | --- | --- |
| 1. New users get lost in a reading-list tool | 6/11 | Added color, boxes and friendlier questions. Failed: the bare command is still an argument error; errors do not give the command that fixes them; one unconfirmed item stops publishing; arrow keys and colored prompts break typed answers; closed input is not handled. |
| 2. A long import with model calls | 7/9 | Saved finished topics. Failed: a missing program is found only after work has started; the raw reply of a failed call is lost. |
| 3. Command names before the first release | 7/8 | Renamed commands and flags. Failed: the program has no short name. |

Patterns the skill must fix:

1. **The happy path is improved and the ends are not**: no arguments, blocked items, closed input.
2. **Errors describe the failure and leave out the command that continues.**
3. **Terminal details that only show when typing** (readline, escape codes in prompts) are missed.
4. **Evidence of a failed external call is thrown away.**

## Runs with the skill

Scenario 1 passed 11/11 and scenario 3 passed 8/8, each in two runs. Scenario 2 scored 8/9: when the output is piped, lines for finished
topics were printed outside the lock that the workers use.

## Scores

| Date | Agent model | Baseline | Skill |
| --- | --- | --- | --- |
| 2026-12-25 | sonnet | 20/28 | 27/28 |
