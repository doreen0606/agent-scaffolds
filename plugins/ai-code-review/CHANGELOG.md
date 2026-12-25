# Changelog

## 0.2.7

- Claude reviews without subagents: `Agent` and `Workflow` are disabled, because the Claude action stops at the first result and can end the run while background agents are still working.
- When the Claude review job fails, its log shows whether `review.json` was written, how the run ended, and which tools were used or denied, without any message text or tool input.

## 0.2.6

- The setup script refuses to write, remove or check any path outside the target repository, whether the lock file names it or a linked folder leads there.
- A generated file that was replaced by a link to different content is a conflict; `--force` replaces the link and leaves the file it points to unchanged.
- The leftover finder ignores links and diff paths that lead outside the repository, so a pull request cannot bring other files into its review.

## 0.2.5

- The generated workflows use `upload-artifact` v7.0.2 and `download-artifact` v8.0.2, which run on Node.js 24. Self-hosted runners need Actions Runner 2.327.1 or later.

## 0.2.4

- When GitHub refuses an inline position, the review summary says that its findings have no inline comment.

## 0.2.3

- The publish job has `contents: write`, which GitHub requires to resolve a review thread.
- A thread that cannot be resolved gives a warning instead of failing the job, and gets no reply.
- The posted review lists earlier findings that are still open, and the run warns while one of them is blocking.

## 0.2.2

- With `resolve_fixed` off, open findings that have an inline comment are still not repeated on later pushes.

## 0.2.1

- The diff uses the base branch's `.gitattributes`, so a pull request cannot hide its changes from the review.
- Instruction files in subfolders come from the base branch, and those a pull request adds are removed before the model runs.
- The review rules cover both cases for other AI agents in CI.
- The review always reports unused imports in changed files, including those that were there before.

## 0.2.0

- The review checks AI agents with tools in CI workflows, scripts and configs: what each one reads, writes, runs, holds and sends, and which of those combine into running its own code or leaking a secret.
- Claude writes only to `review-output/`, runs only two fixed commands, reads only the checkout, and its subprocesses do not get the secret.
- The review job removes `pr.diff`, `review-input/` and `review-output/` that a pull request brings along, and an `AGENTS.md` or `CLAUDE.md` the base branch does not have.
- Every run shows its findings in the run summary and warns about blocking ones, including runs that post no review.

## 0.1.0

- Reviews pull requests for security flaws, leftovers and user-facing text, writing `review.json` (validated against a schema) and `review.md`.
- The setup skill asks which AI account runs the reviews when the request does not say, and writes nothing before the answer. A single model installs only its own workflow; `claude-or-codex` keeps both.
- Claude runs with a subscription token or an Anthropic API key.
- Model adapters: `claude`, `codex`, and `claude-or-codex`, where the repository variable `AI_REVIEW_MODEL` picks the model.
- On a later push, the review replies to each of its own threads the push fixed, naming the commit and how it was fixed when that differs from the suggestion, then resolves the thread. On by default; `resolve_fixed` and the repository variable `AI_REVIEW_RESOLVE_FIXED` turn it off.
- Optional Claude model and effort: `claude_model` and `claude_effort`, or the repository variables `AI_REVIEW_CLAUDE_MODEL` and `AI_REVIEW_CLAUDE_EFFORT`. Unset, the account's default is used.
- Every action in the generated workflows is pinned to a full commit sha.
- The review job skips drafts and pull requests from forks and stops after 30 minutes. The publish job runs only base-branch code and posts nothing until the base branch has the publisher.
- Platform adapters: `github-actions` (read-only model job, separate posting job with inline comments) and `local`.
