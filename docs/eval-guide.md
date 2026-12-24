# Eval guide

Every skill in a plugin has its tests in `plugins/<plugin>/evals/<skill>/`. There are three files,
each with a different job.

| File | Answers | Runner | Cost |
| --- | --- | --- | --- |
| `trigger-eval.json` | Does the description fire on the right requests and stay quiet on near-misses? | `ci/run_trigger_evals.py` | 1 short model call per query |
| `behavior-eval.json` | With the skill loaded, does the agent do the job? Without it, does it fail? | `ci/run_behavior_evals.py` | 1 agent run + 1 grading call per scenario per arm |
| `baseline.md` | What went wrong without the skill (RED evidence, written by hand from the baseline run) | none | none |

## Trigger evals

About 20 realistic prompts. Aim for 60% should-trigger. The valuable ones are the **near-miss
negatives**: requests that share keywords but need a different skill.

```json
[
  {"query": "add a deploy to cloudflare button so friends can self-host this", "should_trigger": true},
  {"query": "deploy my Astro blog to Cloudflare Pages", "should_trigger": false}
]
```

```bash
python3 ci/run_trigger_evals.py                      # every skill; judge via the claude CLI
python3 ci/run_trigger_evals.py --skill my-skill --runs 3
ANTHROPIC_API_KEY=... python3 ci/run_trigger_evals.py --backend api   # in CI
```

The judge sees one skill's description in isolation. An agent's real selection weighs every
installed skill, so this is a proxy. It still catches the two failures that matter: too vague
(false triggers) and too narrow (misses). A false trigger fails the run.

## Behavior evals

`files` entries are copied into a fresh working directory before each run.

```json
[
  {
    "query": "Make this Worker deployable with a Deploy to Cloudflare button for other people.",
    "files": ["fixtures/plain-worker"],
    "expected_behavior": [
      "wrangler.toml does not contain a database_id or account_id",
      "Every secret has a description under package.json cloudflare.bindings"
    ]
  }
]
```

- `files`: paths relative to `plugins/<plugin>/evals/<skill>/`. A directory's *contents* are copied to the
  work dir root, and a file is copied by name.
- `expected_behavior`: each item must be checkable from the final files plus the agent's reply.
  Write "wrangler.toml has no database_id", not "handles config well".

- `undecided`: `true` marks a request that gives no clue, such as "add AI review". Every setup skill
  has at least one. It expects a question for each undecided port that offers every selectable
  adapter, and no written files. The run is a single turn, so the reply ends with the question.

```bash
python3 ci/run_behavior_evals.py --skill cloudflare-self-hosting            # baseline + with-skill
python3 ci/run_behavior_evals.py --skill cloudflare-self-hosting --arm skill
python3 ci/run_behavior_evals.py --skill cloudflare-self-hosting --model haiku --out /tmp/report.md
```

Each scenario runs in two arms:

- **baseline**: the agent runs with every skill disabled.
- **skill**: the whole plugin is copied into `<workdir>/.plugin-under-test/` and the skill is
  linked into the folder the agent reads skills from, so setup skills can reach their adapters.
  The copy stays inside the work dir because agents refuse to run scripts that resolve outside
  it, and the judge does not see it.

A judge call grades each `expected_behavior` item PASS/FAIL with evidence.

## Agents

| `--agent` | Status | Skill folder | Notes |
| --- | --- | --- | --- |
| `claude` | verified | `.claude/skills/` | `claude -p`, file tools and a short Bash allowlist |
| `codex` | unsupported | `.agents/skills/` | Add a runner class to `ci/agents.py` that calls `codex exec` |

The judge is a separate one-shot call (`--backend cli` uses the logged-in `claude` CLI,
`--backend api` needs `ANTHROPIC_API_KEY`). It grades text, so its model does not need to match
the agent under test.

**The point of the comparison:** a skill is worth keeping only if `skill` clearly beats
`baseline`. If the baseline already passes, the skill teaches nothing. Cut it or aim it at
what actually failed.

Isolation caveats:

- **This is a permission boundary, not a sandbox.** The agent runs as you, with your environment.
  It gets file tools, `ls`/`mkdir`/`openssl rand`, the skill's own `scripts/`, and no MCP servers.
  General `python3`/`node` are not allowed, so agent-written tests are not executed; the judge
  reads them. **Only evaluate skills and fixtures you trust.** For contributed skills, run the
  script inside a container with a throwaway `HOME` and only an API key.
- Plugins and user-level hooks can still inject context. Pass `--bare` for a cleaner run. That
  needs `ANTHROPIC_API_KEY`, because bare mode skips the keychain.

## The loop (RED → GREEN → REFACTOR)

1. Write `behavior-eval.json` scenarios from tasks you actually do.
2. `--arm baseline` → read the transcripts → write `baseline.md` with the failures you saw and a
   score row.
3. Write the smallest `SKILL.md` that fixes *those* failures.
4. `--arm skill` → fix whatever still fails → re-run both arms and add the score row:
   `| YYYY-MM-DD | <model> | <baseline>/<n> | <skill>/<n> |`. CI requires the latest row's skill
   score to beat its baseline score.
5. Re-run on each model and agent you claim in the support matrix.
