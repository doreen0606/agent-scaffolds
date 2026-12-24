---
name: setting-up-__PLUGIN__
description: REPLACE ME. Sets up <the workflow> in a repository by choosing one adapter per port from what the repository already uses, then generating the files with a lock that records the choice. Use when <the requests that should load it>. Not for <near-misses that share keywords>.
---

# Setting up __PLUGIN__

This skill recommends an architecture and then generates it. It never writes the scaffold's
files by hand: `scripts/scaffold.py` writes them, records them in `.scaffolds/__PLUGIN__.json`,
and refuses to overwrite files someone edited.

## Workflow

```
- [ ] 1. Inspect the target repo
- [ ] 2. List the options
- [ ] 3. Recommend one adapter per port, with the reason
- [ ] 4. Show the plan, then apply it after the user agrees
- [ ] 5. Tell the user what to add before the first run
```

1. **Inspect the target repo.** Look for what each port depends on:
   - AI runtimes in use: `AGENTS.md`, `CLAUDE.md`, `.agents/`, `.claude/`
   - CI platform: `.github/workflows/`, `.gitlab-ci.yml`
   - files the scaffold would touch, and an existing `.scaffolds/__PLUGIN__.json`

   Ask the user only what the repo cannot show, such as which subscription or API key they have.
2. **List the options.** Run `python3 scripts/scaffold.py options`. Each adapter states its
   status and when to choose it.
3. **Recommend.** Answer with a decision tree, one branch per port:
   ```text
   <port> ── <what the repo or user showed> ──▶ <adapter> (<status>): <why>
   ```
   Say plainly when an adapter is `documented`: it follows the provider's docs and has not been
   run. Never pick an `unsupported` adapter.
4. **Plan, then apply.** Run
   `python3 scripts/scaffold.py plan --target <repo> --use <port>=<adapter> ...` and show the
   output. After the user agrees, run the same command with `apply`. If the plan lists conflicts,
   show them and ask; use `--force` only with the user's approval.
5. **Hand over.** Repeat the "Before the first run" list from the output. Tell the user to commit
   the generated files together with `.scaffolds/__PLUGIN__.json`, and that
   `python3 scripts/scaffold.py check --target <repo>` reports later edits.

## Changing the choice later

Run `apply` again with a different `--use`. Files only the old adapter needed are removed unless
someone edited them, which the plan lists as conflicts.

## Rules

- Generated files are changed in the plugin, then re-applied; never patch the generated copy.
- Secrets are named, never written into a file.
- REPLACE ME: the domain rules this workflow needs.
