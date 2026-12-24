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
- [ ] 3. Recommend one adapter per port, with the reason
- [ ] 4. Show the plan, then apply it
- [ ] 5. Tell the user what to add before the first run
```

1. **Inspect the target repo.**
   - AI runtime in use: `CLAUDE.md` or a `.claude/` folder point to one runtime, `AGENTS.md`
     or `.agents/` alone to the other. The user's words about subscriptions and keys decide
     over file hints.
   - Code host: `.github/` means GitHub.
   - An existing `.scaffolds/ai-code-review.json` means this is a change or an upgrade.
2. **List the options.** Run `scaffold.py options`.
3. **Recommend.** Answer with this tree filled in, one line per port, and the reason:
   ```text
   model ──── <what the repo or user showed> ──▶ <adapter> (<status>): <why>
   platform ─ <what the repo showed> ─────────▶ <adapter> (<status>): <why>
   ```
   | The user has or wants | model |
   | --- | --- |
   | A Claude subscription or an Anthropic key | `claude` |
   | An OpenAI API key, and runs Codex | `codex` |
   | One model now, switching later by a setting without editing files | `claude-or-codex`, with `--set default_model=<the model used now>` |

   | Code host | platform |
   | --- | --- |
   | GitHub | `github-actions` |
   | Anything else, or reviews by hand | `local` |

   Say plainly when a chosen adapter is `documented`: it follows the provider's docs and has
   not been run end to end. Pass the review language the request names as
   `--set language=<code>` (for example `zh-TW`); when it names none, use the default `en` and
   say how to change it later. With `github-actions`, resolving fixed findings is on by default:
   on a later push the review replies to each of its own threads that the push fixed, naming
   the commit and how it was fixed when that differs, then resolves the thread. Pass
   `--set resolve_fixed=false` only when the request asks to keep threads open. For Claude, the
   model and effort stay unset, which uses Claude Code's default for the account; pass
   `--set claude_model=<alias or name>` (for example `opus`) and
   `--set claude_effort=<low|medium|high|xhigh|max>` only when the request names them. Do not
   stop to ask about anything the defaults cover.
4. **Plan, then apply.** Run
   `scaffold.py plan --target . --use model=<id> --use platform=<id> [--set KEY=VALUE]`,
   show the result, then run the same command with `apply`. When the request already states
   what the user wants, apply without asking again. If the plan lists conflicts, show them and
   ask; use `--force` only with the user's approval.
5. **Hand over.** Repeat the "Before the first run" list from the output, with how to create each
   secret. Explain how the review is published: a read-only job runs the model, and a separate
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
