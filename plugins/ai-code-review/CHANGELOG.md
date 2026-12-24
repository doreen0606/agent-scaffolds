# Changelog

## 0.1.0

- Reviews pull requests for security flaws, leftovers and user-facing text, writing `review.json` (validated against a schema) and `review.md`.
- Model adapters: `claude`, `codex`, and `claude-or-codex`, where the repository variable `AI_REVIEW_MODEL` picks the model.
- The review job skips drafts and pull requests from forks and stops after 30 minutes. The publish job runs only base-branch code and posts nothing until the base branch has the publisher.
- Platform adapters: `github-actions` (read-only model job, separate posting job with inline comments) and `local`.
