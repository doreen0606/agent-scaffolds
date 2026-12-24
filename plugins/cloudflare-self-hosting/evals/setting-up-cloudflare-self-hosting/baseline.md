# Baseline: setting-up-cloudflare-self-hosting

Produced with `python3 ci/run_behavior_evals.py --skill setting-up-cloudflare-self-hosting --arm baseline`
on 2026-12-24 with sonnet. The scores are 4/9, 0/6 and 2/5, so 6/20 in total.

## Failures without the skill

- Scenario 1 (deploy button for a D1 and Queue app) failed these: the deploy form does not tell the deployer how to generate the encryption key; the Worker does not verify the Access JWT itself; the Todoist token is not encrypted with AES-GCM; nothing creates the Queue during build; there is no lock file.
- Scenario 2 (deployed copies get no updates) failed all six: no update workflow outside `.github/workflows`, and no merge that avoids force-push, merges three-way, keeps the deployer's workflows and limits the token to `contents: write`; there is no lock file.
- Scenario 3 (API open right after deploy) failed these: placeholder values do not make the API refuse requests; there is no 401 without a valid JWT; the README has no Restrict step.

## Scores

| Date | Agent model | Baseline | Skill |
| --- | --- | --- | --- |
| 2026-12-24 | sonnet | 6/20 | 20/20 |
