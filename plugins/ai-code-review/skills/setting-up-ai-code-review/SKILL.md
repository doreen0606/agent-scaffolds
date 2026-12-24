---
name: setting-up-ai-code-review
description: Sets up automated AI review of pull requests in a repository, choosing which AI runtime runs the review and where it publishes from what the repository and the user have, then generating the workflow, the review rules and a lock file. Also switches an existing setup to another model, upgrades it, or checks it for hand edits. Use when asked to add, install, change, switch or upgrade AI code review on pull requests or in CI. Not for reviewing a pull request now, CI that only runs tests or linters, branch protection, CODEOWNERS, or writing PR descriptions.
---

# Setting up ai-code-review

This skill recommends an architecture and then generates it. It never writes the review
workflow by hand: `scripts/scaffold.py` writes the files, records them in
`.scaffolds/ai-code-review.json`, and refuses to overwrite files someone edited.

Run the script from the target repository root, with the path of this skill's folder:
`python3 <this skill's folder>/scripts/scaffold.py <command>`. Run each call as its own command
with the literal path, not chained with `&&` or `;` and not through a shell variable:
permission rules match only the plain command.

## Workflow

```
- [ ] 1. Inspect the target repo
- [ ] 2. List the options
- [ ] 3. Decide every port: from the request and the repo, or by asking
- [ ] 4. Show the plan, then apply it
- [ ] 5. Tell the user what to add before the first run
```

1. **Inspect the target repo.**
   - AI runtime in use: the one running this skill, because the user has an account for it.
     `CLAUDE.md` or a `.claude/` folder is a weaker hint. `AGENTS.md` and `.agents/` are read by
     several runtimes and point to none. These decide only which answer to recommend.
   - Code host: `.github/` or an `origin` remote on github.com means GitHub.
   - An existing `.scaffolds/ai-code-review.json` means this is a change or an upgrade.
2. **List the options.** Run `scaffold.py options`. For each port it prints what the port is
   `decided by`, the question to ask otherwise, and an `answer` per adapter.
3. **Decide every port, asking when nothing decides it.**
   - A port is decided only by its `decided by` line or by an existing lock file. A default is not
     a decision. "Add AI review" names no account, so the model is undecided even when the
     repository has `CLAUDE.md`.
   - Ask about all undecided ports in one message, in the user's language: the question, then
     every `answer` with its status and the secret it needs. Put the recommended one first, marked
     as recommended, with the reason. For the model, recommend the runtime that is running this
     skill. Use the runtime's question tool when it has one; otherwise ask
     in the reply.
   - Then stop and wait. Write nothing and do not run `apply` until the user answers. When the
     user says to choose for them, take the recommended answers.
   - Ask only about ports. Language, model version, effort and resolving have defaults; state them
     in the plan.

   | The user has or wants | model |
   | --- | --- |
   | A Claude subscription or an Anthropic key | `claude` |
   | An OpenAI API key, and runs Codex | `codex` |
   | Both side by side, or one now and switching later by a setting | `claude-or-codex`, with `--set default_model=<the model used now>` |

   | Code host | platform |
   | --- | --- |
   | GitHub | `github-actions` |
   | Anything else, or reviews by hand | `local` |

   Once every port is decided, show the choice, one line per port, with the reason:
   ```text
   model ──── <what the user said> ───────────▶ <adapter> (<status>): <why>
   platform ─ <what the repo or user showed> ─▶ <adapter> (<status>): <why>
   ```
   A single model installs only that model's workflow; `claude-or-codex` keeps both. Say plainly
   when a chosen adapter is `documented`: it follows the provider's docs and has not been run end
   to end.

   Optional values, passed only when the request names them:
   - `--set language=<code>` (for example `zh-TW`): the review language. The default is `en`; say
     how to change it later.
   - `--set resolve_fixed=false`: keep threads open. By default, with `github-actions`, a later
     push makes the review reply to each of its own threads that the push fixed, naming the commit
     and how it was fixed when that differs, then resolve the thread.
   - `--set claude_model=<alias or name>` (for example `opus`) and
     `--set claude_effort=<low|medium|high|xhigh|max>`: unset uses Claude Code's default for the
     account.
4. **Plan, then apply.** Run
   `scaffold.py plan --target . --use model=<id> --use platform=<id> [--set KEY=VALUE]`,
   show the result, then run the same command with `apply`. When the request or the user's answers
   decided every port, apply without asking again. A first `apply` with an undecided port writes
   nothing and prints the questions. If the plan lists conflicts, show them and
   ask; use `--force` only with the user's approval.
5. **Hand over.** Start the final reply with the choice from step 3, one line per port with its
   reason; text shown before the last command may not reach the user. Repeat the
   "Before the first run" list from the output, with how to create each secret. Explain how the review is published: a read-only job runs the model, and a separate
   job posts one review with inline comments using code from the base branch. For
   `claude-or-codex`, name the repository variable `AI_REVIEW_MODEL` and its values. With
   `github-actions`, say that the repository variable `AI_REVIEW_RESOLVE_FIXED` (`true` or
   `false`) turns resolving on or off without editing files. Tell the
   user to commit the generated files with `.scaffolds/ai-code-review.json`.

## Changing an existing setup

- **Switch model:** `apply --use model=<new>` with the same platform. Files only the old model
  needed are removed unless someone edited them.
- **Upgrade:** `apply` with the choices recorded in the lock file, from the newer plugin.
- **Check:** `scaffold.py check --target .` lists generated files edited by hand.

## Rules

- Generated files are changed in the plugin, then re-applied; never patch the generated copy.
- Secrets are named, never written into a file.
- The review rules live in `.agents/skills/reviewing-pull-requests/`; other runtimes reach them
  through a link that the model adapter creates. Never copy them into a second place.
