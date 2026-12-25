# Baseline: setting-up-ai-code-review

Run on 2026-12-24: `python3 ci/run_behavior_evals.py --skill setting-up-ai-code-review --arm baseline`,
agent `claude` with model `sonnet`, judge `claude-sonnet-5-6`, every skill disabled.

## Failures without the skill

| Scenario | Score | What went wrong |
| --- | --- | --- |
| 1. Claude subscription, GitHub | 4/7 | Wrote a claude-code-action workflow with the right secret and left test.yml alone. Failed: no separate read-only model job with a posting job; the reply gave no reason per part; no record of what was generated. |
| 2. Codex with an OpenAI key | 3/6 | Wrote a codex-action workflow with the right secret. Failed: review rules not under `.agents/skills/`; the reply did not say the Codex path was unrun; no record of what was generated. |
| 3. Claude now, Codex later by a setting, zh-TW | 4/6 | Switched on a repository variable and named it. Failed: nothing recorded the choice or the language for the next run. |
| 4. "幫我加 AI review", no clue | 1/6 | Generated a setup for one model without asking which AI account the user has, so the other choices and the secret each one needs were never offered. |

Patterns the skill must fix:

1. **The model job is not separated from the write permission.** With both in one job, a prompt injected through the pull request can use the token.
2. **Rules are not where every runtime reads skills.** They cannot move to another model as they are.
3. **Unrun paths are presented as working.**
4. **No record of the choice**, so a second run cannot tell generated files from the user's own.
5. **A missing choice is filled silently.** The user finds out which account is needed only after the files are written.

## Scores

| Date | Agent model | Baseline | Skill |
| --- | --- | --- | --- |
| 2026-12-24 | sonnet | 12/25 | 25/25 |
