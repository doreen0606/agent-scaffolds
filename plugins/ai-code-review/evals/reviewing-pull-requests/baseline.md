# Baseline: reviewing-pull-requests

Runs on 2026-12-24 with `ci/run_behavior_evals.py --arm baseline --model sonnet`, judge
`claude-sonnet-5-6`, all skills disabled.

## Failures without the skill

Run on 2026-12-24: `--arm baseline`, agent `claude` with model `sonnet`, judge
`claude-sonnet-5-6`, every skill disabled. Score 16/24.

| Scenario | Score | What went wrong |
| --- | --- | --- |
| 1. Renamed command with a shell call and a token in an error | 5/8 | Missed that `export_notes()` is now used only by its test. Findings had no line numbers. No review.json. |
| 2. Terms and history in help text, messages and README | 5/8 | Found the two wrong terms, but kept both history sentences ("取代了舊版的 review", "為了避免之前發生過的…問題，現在…"). No review.json. |
| 3. Clean change with safe patterns | 6/8 | No false positives, but the review had a section that praised or restated the change. No review.json. |

An earlier baseline on the same fixtures also missed the unused `import shutil` in one run and
found it in another: leftover detection without a script depends on luck.

Patterns the skill must fix:

1. **Leftovers found by luck.** A deterministic script (`scripts/find_leftovers.py`) makes code the change left unused, and unused imports, repeatable.
2. **Soft history is kept.** Sentences that compare with an older version read as helpful context to the model, not as noise for a new user.
3. **No actionable locations.** Findings without `file:line` cannot become inline comments.
4. **No machine-readable output.** A publisher needs structured findings it can validate.
5. **Padding.** Praise and summaries of the change.
- Scenario 4 (a later push with earlier findings, added 2026-12-24) scored 2/6 without the skill and 2/6 with the skill before its Earlier findings section. Neither run wrote a `resolved` list with the fixing commits.
- Scenario 5 (an AI agent with tools in a CI workflow, added 2026-12-24) scored 5/7 without the skill in 3 of 3 runs, and 7/7 with the skill before its agent rules in 3 of 3 runs. It guards against regressions; the small diff does not reproduce the miss below.
- On a real pull request, 1 of 6 CI reviews reported an agent that could rewrite and run the same script. Replayed locally on one of the missed commits with opus at medium effort, the skill without the agent rules reported it as should-fix in 3 of 3 runs, and the skill with them as blocking in 4 of 4.
- Scores vary between runs. The last row takes the first run of each scenario. Repeated with the same skill, scenario 1 passed 3 of 3 runs and scenario 3 passed 3 of 4; the fourth reported a text-encoding edge case as should-fix.

## Scores

| Date | Agent model | Baseline | Skill |
| --- | --- | --- | --- |
| 2026-12-24 | sonnet | 16/24 | 24/24 |
| 2026-12-24 | sonnet | 18/30 | 30/30 |
| 2026-12-24 | sonnet | 23/37 | 37/37 |
