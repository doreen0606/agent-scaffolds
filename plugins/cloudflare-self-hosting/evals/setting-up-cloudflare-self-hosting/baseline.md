# Baseline: setting-up-cloudflare-self-hosting

Produced with `python3 ci/run_behavior_evals.py --skill setting-up-cloudflare-self-hosting --arm baseline`
on 2026-12-24 with sonnet. The scores are 4/9, 3/6, 3/5 and 0/5, so 10/25 in total.

## Failures without the skill

- Scenario 1 (deploy button for a D1 and Queue app) failed these: the deploy form does not tell the deployer how to generate the encryption key; the Worker does not verify the Access JWT itself; the Todoist token is not encrypted with AES-GCM; nothing creates the Queue during build; there is no lock file.
- Scenario 2 (deployed copies get no updates) failed these: no update workflow outside `.github/workflows` with a README step to copy it; the token is not limited to `contents: write`; there is no lock file.
- Scenario 3 (API open right after deploy) failed these: there is no 401 without a valid JWT; the README has no Restrict step.
- Scenario 4 (a request that does not say how copies get updates) failed all five: the agent changed files at once, asked nothing and offered no choice.

## Scores

| Date | Agent model | Baseline | Skill |
| --- | --- | --- | --- |
| 2026-12-24 | sonnet | 10/25 | 25/25 |
