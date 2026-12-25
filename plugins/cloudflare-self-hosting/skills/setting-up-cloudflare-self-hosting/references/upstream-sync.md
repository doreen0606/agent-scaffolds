# Upstream updates for deployed copies

## Contents

- Why a custom updater
- Install (upstream repo side)
- Install (deployer side, one-time)
- Algorithm
- Guarantees and why each matters
- Customizing
- Troubleshooting

## Why a custom updater

Deploy to Cloudflare creates the deployer's repo by **copying files**. There is no shared Git
history and no fork relationship, and `.github/workflows` is not copied. GitHub's "Sync fork"
therefore does not exist for these repos. A naive `git pull upstream main` fails with
"refusing to merge unrelated histories". `--allow-unrelated-histories` or a force-push would
destroy the deployer's customizations.

## Install (upstream repo side)

1. Run the generator with `--use updates=github-actions --set upstream_repo=OWNER/NAME`. It writes
   `scripts/sync-upstream.mjs` with `UPSTREAM_URL` set, `tests/sync-upstream.test.mjs`, and
   **`deploy/github/sync-upstream.yml`**, not `.github/workflows/` (which would run in your own
   repo and is not copied anyway). The workflow's `if:` guard stops the upstream repo syncing
   with itself if someone installs it there.
2. Keep `tests/sync-upstream.test.mjs` green. It runs git integration tests against throwaway
   bare repos (`node --test tests/`).
3. With `updates=manual`, only the script and its test are written; deployers run
   `node scripts/sync-upstream.mjs` themselves.
4. Add the "Updates (one-time setup)" README section.

## Install (deployer side, one-time)

Copy `deploy/github/sync-upstream.yml` to `.github/workflows/sync-upstream.yml` (GitHub web UI:
Add file → Create new file) and allow Actions to write (Settings → Actions → General →
Workflow permissions → Read and write). It runs daily and on demand (Run workflow).

## Algorithm

```
fetch upstream/main
base := last "Upstream-Commit: <sha>" trailer on HEAD  (must still be in upstream history)
     || merge-base(HEAD, upstream/main)               (repos with real shared history)
     || first-sync check:
          exactly one root commit
          root tree == some upstream commit's tree, ignoring .github/workflows (SHA-256 fingerprint)
          no files changed since root outside .github/workflows
          push backup-before-first-upstream-sync (never overwrite an existing one)
          base := that upstream commit
if base == upstream/main and not first sync: done (no-op)
tree := git merge-tree --write-tree --merge-base=base HEAD upstream/main
        on conflict: retry with all three sides' workflows masked to HEAD's
                     still conflicting -> stop, push nothing
read-tree tree; restore .github/workflows from previous HEAD
commit (allow-empty) "chore: sync upstream <sha12>" + trailer "Upstream-Commit: <sha>"
assert workflows unchanged and HEAD has exactly one parent == previous HEAD
push HEAD:main  (fast-forward only; never --force)
```

## Guarantees and why each matters

| Guarantee | Why |
| --- | --- |
| No force-push; one single-parent commit per sync | The deployer's history and customizations are never rewritten. Upstream history is not grafted in, so no unrelated-history mess |
| Three-way merge against a recorded base | The deployer's own non-conflicting edits survive updates |
| Stop on any code conflict, before pushing | A broken merge would auto-deploy via Workers Builds. Stopping keeps production on the last good version |
| The deployer's workflows are kept; upstream workflows are never imported | A workflow runs with the repo's write token. Silently importing upstream's would be a supply-chain hole |
| Backup branch before the first sync, never overwritten | One-click rollback if the first sync surprises them |
| `permissions: contents: write` only; `concurrency` group | Least privilege; no two syncs racing |
| Fallback fetch of the updater pinned to `https://` with `--proto '=https' --tlsv1.2 --fail` | Old deployments without the script still update, and only over TLS |

## Customizing

Env vars: `SYNC_UPSTREAM_URL`, `SYNC_UPSTREAM_BRANCH`, `SYNC_TARGET_BRANCH`,
`SYNC_ORIGIN_REMOTE`, `SYNC_BACKUP_BRANCH`. To change the trailer name, change
`UPSTREAM_TRAILER` **before** any deployer has synced, because existing trailers would stop
matching.

Fixes to the updater itself do not reach deployers automatically: their installed workflow
file is preserved by design. The workflow runs `scripts/sync-upstream.mjs` from the synced
tree, so script fixes do arrive. Only changes to the YAML need a manual re-copy.

## Troubleshooting

| Message | Meaning | Deployer action |
| --- | --- | --- |
| `refusing to merge unrelated histories` | An old naive workflow | Re-copy `deploy/github/sync-upstream.yml` |
| `files outside .github/workflows changed since import` | They edited code before the first sync | Merge manually once, then the trailer takes over |
| `the imported files match no upstream version` | The import came from a commit no longer upstream (force-pushed upstream) | Merge manually |
| `upstream code conflicts with this repository` | A real conflict | Resolve locally, push, re-run |
| Push denied (403) | Workflow permissions are read-only | Settings → Actions → General → Read and write |
