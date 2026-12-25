# cloudflare-self-hosting

Turns a personal Cloudflare Workers app into a template strangers can deploy to their own
account with a Deploy to Cloudflare button, without exposing a fresh copy, keeping credentials in
plaintext, or losing the author's later updates.

## What it does

Generates tested login, encryption, provisioning and update code for a Worker, then makes its
config account-neutral so a Deploy button works for anyone.

- **Use when:** you add a Deploy to Cloudflare button, protect a self-hosted Worker with
  Cloudflare Access, encrypt credentials a Worker stores in D1, or deployed copies cannot pull
  updates.
- **Not for:** Cloudflare Pages static sites, CI/CD for your own production Worker, Zero Trust
  network setup, or deploy buttons on other platforms.

## Architecture

```text
 deployer clicks Deploy ──▶ copy of the repo in THEIR Git account + THEIR Cloudflare account
                                   │
 request ──▶ Worker ──▶ accessGate ─┼─ placeholders still set ─────────▶ 503 NOT_CONFIGURED
                  (core)            ├─ no or bad Access JWT ─────────────▶ 401
                                    ├─ localhost and LOCAL_DEV_MODE ──────▶ allow (dev only)
                                    └─ valid JWT: RS256 via team JWKS,
                                       iss, aud, exp ────────────────────▶ handler
                                                                             │
                                          stored credentials ◀── encryptJson (AES-GCM, core)

 first deploy / every build              later versions of the author's repo
 ┌─ port: provisioning ───────────┐      ┌─ port: updates ─────────────────────────┐
 │ deploy-script: prebuild creates │      │ github-actions: scheduled workflow,     │
 │   missing Queues, keys once     │      │   three-way merge, one commit, stop on  │
 │ none: button provisions D1/KV   │      │   conflict                              │
 └─────────────────────────────────┘      │ manual: same script, run by hand        │
                                          │ none: copies stay on their version      │
                                          └─────────────────────────────────────────┘
```

Files the generator writes into the target repository:

```text
src/access-auth.ts, src/access-gate.ts, src/crypto.ts   core: verification, gate, encryption
tests/security.test.mjs                                 core
.dev.vars.example, THIRD_PARTY_NOTICES.md               core
scripts/sync-upstream.mjs, tests/sync-upstream.test.mjs  updates=github-actions | manual
deploy/github/sync-upstream.yml                         updates=github-actions
scripts/prepare-build.mjs, scripts/deploy.mjs,
tests/deploy.test.mjs                                   provisioning=deploy-script
.scaffolds/cloudflare-self-hosting.json                 lock: version, choices, file hashes
```

The setup skill then edits the files only the app knows: `wrangler.toml`, `package.json`,
`.gitignore`, the API handlers and the README.

Some generated files are adapted from [taiwan-fin-hub](https://github.com/kevchentw/taiwan-fin-hub)
(MIT). [THIRD_PARTY_NOTICES.md](core/templates/THIRD_PARTY_NOTICES.md) lists them with the license.

## Decision path

The setup skill settles each question from the request and the repository. When neither does, for
example after "make this self-hostable", it asks and writes nothing until it has an answer.

```text
How should deployed copies get your later versions?
├─ automatically, copies live on GitHub ───────────▶ updates=github-actions
├─ by hand, or copies live on GitLab ──────────────▶ updates=manual
└─ not at all, deployers own their copy ───────────▶ updates=none
          ▼
Does the app, now or in a planned version, need a Queue or a key generated on first deploy?
├─ yes ──▶ provisioning=deploy-script
└─ no ───▶ provisioning=none
```

| Decision | Choice | Because | Trade-off |
| --- | --- | --- | --- |
| Update path | Asked, unless the request says where copies live or how they update | The author knows how many copies to support; the repository does not show it | One question before a first setup |
| Login | Cloudflare Access, with the JWT verified in the Worker | Per-user identity without the app storing passwords; edge config alone can be bypassed or misconfigured | Deployers must enable Access and copy two values |
| Before setup is finished | Refuse every request (503) | A fresh copy is public until the deployer configures Access | The app looks broken until setup is done |
| Stored credentials | AES-GCM with a deployer-generated key | The database only ever holds ciphertext | A lost key means credentials are re-entered |
| Generated code | Written by the generator, never edited | The security code is tested as shipped | App-specific needs go around it, not into it |
| Update workflow location | `deploy/github/`, copied by the deployer once | Deploy to Cloudflare does not copy `.github/workflows` | One manual step per deployer |
| Merging updates | Three-way merge, single commit, stop on conflict | Keeps the deployer's changes and workflows; never force-pushes | Conflicts need a human |

## Support matrix

| Port | Adapter | Status | Notes |
| --- | --- | --- | --- |
| updates | github-actions | documented | Merge logic tested against real git repositories; the workflow has not run on GitHub |
| updates | manual | documented | Same script and tests; not run by a deployer |
| updates | none | verified | Writes nothing |
| provisioning | deploy-script | documented | Tested with a stubbed wrangler; not run on Workers Builds |
| provisioning | none | verified | Writes nothing |

## Install

Claude Code:

```bash
/plugin marketplace add doreen0606/agent-scaffolds
/plugin install cloudflare-self-hosting@agent-scaffolds
```

Codex, from a clone of this repository:

```bash
./install.sh --target codex cloudflare-self-hosting
```

## Usage

In the Worker's repository, ask the agent:

```text
I want friends to deploy their own copy of this app on their Cloudflare account with one click.
```

The `setting-up-cloudflare-self-hosting` skill audits the repository, explains its choice per
port, generates the files and wires them in. The generator by hand, from the repository root,
where `SKILL_DIR` is the installed skill folder:

```bash
python3 "$SKILL_DIR/scripts/audit_deploy_readiness.py" .
python3 "$SKILL_DIR/scripts/scaffold.py" options
python3 "$SKILL_DIR/scripts/scaffold.py" apply --target . \
  --use updates=github-actions --use provisioning=deploy-script \
  --set app_name=habit-tracker --set upstream_repo=OWNER/habit-tracker
node --test tests/
python3 "$SKILL_DIR/scripts/audit_deploy_readiness.py" .     # expect 0 FAIL
```

## Security model

- **Untrusted:** every request until its Access JWT verifies, and every value in the deploy form
  until it differs from the placeholders.
- **Fail closed:** placeholder `TEAM_DOMAIN` or `POLICY_AUD` returns 503 for every API request;
  a missing or invalid JWT returns 401. The local-development bypass needs `LOCAL_DEV_MODE` and a
  localhost host.
- **Secrets:** the deploy form collects them; none has a usable default in the repository.
  Generated keys are created once and passed through a 0600 temporary secrets file, never argv.
- **Updates:** the sync workflow holds `contents: write` only, never force-pushes, keeps the
  deployer's `.github/workflows`, and stops on conflict.

## Evaluation

- **Behavior evals** (2026-12-24, sonnet as the agent): 10/25 without the skill and 25/25 with it,
  including a request that does not say how copies get updates.
  Details are in `evals/setting-up-cloudflare-self-hosting/baseline.md`.
- **Trigger evals:** 20 of 20 queries routed correctly over 3 runs each.
- **Template tests:** 49 Node tests for verification, encryption, gating, provisioning and sync.
- **Real-repo trial:** not yet run on a deployed Worker.

## Limitations

- Deployers enable Cloudflare Access and copy the team domain and AUD by hand.
- Each deployer copies the update workflow into `.github/workflows/` once.
- A lost `CONFIG_ENCRYPTION_KEY` cannot be recovered; stored credentials are re-entered.
