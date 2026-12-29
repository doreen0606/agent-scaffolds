# ai-code-review

AI review of pull requests that looks for what a passing test suite does not catch: security
flaws the change introduces, leftovers of removed code, and user-facing text an outside reader
cannot follow. The plugin recommends which model runs the review and where it publishes, then
generates the workflow, the review rules and a lock file into your repository.

## What it does

Adds a pull request review that posts one GitHub review with inline comments, each with a file,
a line and a concrete fix.

- **Use when:** you want every pull request reviewed by an AI model, with Claude, Codex, or a
  setting that switches between them.
- **Not for:** running tests or linters, approving or blocking merges, or auditing a whole
  codebase.

## Architecture

```text
 pull request event
        │
        ▼
 ┌─ job: review ─────────────── permissions: contents read, pull-requests read ─┐
 │ checkout PR head (no stored credentials)                                     │
 │ restore .agents/ rules, .github/ai-review, AGENTS.md, CLAUDE.md from base    │
 │ drop any pr.diff, review-input/, review-output/ the pull request brings      │
 │ git diff base...head > pr.diff                                               │
 │ collect_earlier.py (base copy): its open threads + commits since ──▶         │
 │   review-input/earlier.json                                                  │
 │ model adapter: claude-code-action  │  codex-action                           │
 │   └─ reviewing-pull-requests skill + .agents/ai-review/prompt.md             │
 │        └─ review-output/review.json: findings + resolved ──▶ validate        │
 │ run summary + a warning for blocking findings, upload artifact               │
 └──────────────────────────────────────────────────────────────────────────────┘
        │ review.json (untrusted data)
        ▼
 ┌─ job: publish ───────────── permissions: contents write, pull-requests write ┐
 │ checkout base branch: only trusted code runs here                            │
 │ post_review.py: validate again, keep inline comments on changed lines,       │
 │                 neutralise @mentions, POST one review (event COMMENT)        │
 │                 list earlier findings that are still open                    │
 │                 --resolve: resolve thread, reply "fixed in <commit>" (+ how) │
 └──────────────────────────────────────────────────────────────────────────────┘
```

Files in the target repository:

```text
.agents/skills/reviewing-pull-requests/   core: rules, schema, find_leftovers.py, validate_review.py
.agents/ai-review/prompt.md               core: the task, without pull request text
.claude/skills/reviewing-pull-requests ─▶ link to the folder above (claude adapters)
.github/workflows/ai-review-<model>.yml   model adapter, GitHub only
.github/ai-review/post_review.py          platform adapter: posts, replies, resolves
.github/ai-review/collect_earlier.py      platform adapter: open earlier findings for the model
.github/ai-review/github_api.py           platform adapter: shared GitHub API calls
.scaffolds/ai-code-review.json            lock: version, choices, file hashes
```

## Decision path

The setup skill settles the first two questions from the request and the repository. When neither
does, for example after "add AI review", it asks and writes nothing until it has an answer.

```text
Which AI account will run the reviews?
├─ Claude only: subscription or Anthropic API key ──▶ model=claude
├─ Codex only: OpenAI API key ──────────────────────▶ model=codex
└─ both side by side ───────────────────────────────▶ model=claude-or-codex
                                                       keeps both workflows; the repository
                                                       variable AI_REVIEW_MODEL picks one
          ▼
Where do pull requests live?
├─ GitHub ──────────────────────────▶ platform=github-actions
└─ elsewhere, or review by hand ────▶ platform=local
          ▼
Which language for findings? ──▶ --set language=en | zh-TW | ...
          ▼
Which Claude model and effort? (claude adapters)
├─ the account's default, the default ──▶ leave claude_model and claude_effort unset
└─ a specific one ──────────────────────▶ --set claude_model=opus --set claude_effort=medium
                                          AI_REVIEW_CLAUDE_MODEL, AI_REVIEW_CLAUDE_EFFORT override
          ▼
Resolve threads a later push fixes? (github-actions)
├─ yes, the default ───────────────▶ resolve_fixed=true
└─ keep them for people to close ──▶ --set resolve_fixed=false
                                     AI_REVIEW_RESOLVE_FIXED overrides either
```

| Decision | Choice | Because | Trade-off |
| --- | --- | --- | --- |
| Which model runs | Asked, unless the request names an account or model | It costs money and needs a secret, and the runtime in use or a file such as `CLAUDE.md` only hints at it | One question before a first setup |
| Files per model | Only the chosen model's workflow; both with `claude-or-codex` | A repository holds nothing for a model it does not use | Adding the other model later is a re-apply |
| Who posts comments | `post_review.py`, not the model | Same output for every model; the model job holds no write permission | One more job and an artifact per run |
| Model output format | `review.json` checked against a schema, twice | Code validates model output before acting on it; any model can produce it | The model must follow a fixed shape |
| Where rules come from | Base branch, restored before the model runs | A pull request that edits the rules is not reviewed by its own version of them | A pull request that changes the rules is reviewed by the old ones |
| Pull request title and body | Never in the prompt | They are the easiest place to hide instructions | The reviewer does not see the author's intent |
| Review event | `COMMENT` only | Merging stays a human decision | Findings do not block a merge on their own |
| Switching models | A repository variable with `claude-or-codex` | No file edit when the subscription changes | Two workflow files, one of them skipped on each run |
| Claude model and effort | Unset unless chosen; then `--model` and `--effort`, each checked against its expected shape | The account's default needs no upkeep, and a chosen model is pinned in the repository | An unset default changes when Claude Code changes it |
| Fixed findings | The next run replies with the fixing commit, adds how when it differs from the suggestion, and resolves the thread | Authors see what closed each finding without a person tidying threads | A wrong judgment closes a thread; reopen it by hand |
| Where generated files live | Copied into the target with a lock | Target CI needs no access to this repository; upgrades are a visible diff | Upgrades need a re-apply |

## Support matrix

| Port | Adapter | Status | Notes |
| --- | --- | --- | --- |
| model | claude | documented | The review job has run on a real repository with a subscription token; posting and the API key have not |
| model | codex | documented | Written from the codex-action docs; not run |
| model | claude-or-codex | documented | Claude half as above; Codex half not run |
| platform | github-actions | documented | On a real pull request it posted inline comments and did not repeat open findings; resolving worked with the job set to `contents: write` |
| platform | local | verified | The review skill writes review.json and review.md in the repository |

## Install

Claude Code:

```bash
/plugin marketplace add doreen0606/agent-scaffolds
/plugin install ai-code-review@agent-scaffolds
```

Codex, from a clone of this repository:

```bash
./install.sh --target codex ai-code-review
```

## Usage

In the repository that should get reviews, ask the agent:

```text
Set up AI code review on pull requests. We pay for a Claude subscription. Reviews in zh-TW.
```

The `setting-up-ai-code-review` skill inspects the repository, explains its choice per port, and
runs the generator. If the request names no AI account, it first asks which of Claude, Codex or both
to install. The same steps by hand, from the target repository root, where `SKILL_DIR` is
the installed `setting-up-ai-code-review` folder:

```bash
python3 "$SKILL_DIR/scripts/scaffold.py" options
python3 "$SKILL_DIR/scripts/scaffold.py" plan  --target . --use model=claude --use platform=github-actions --set language=zh-TW
python3 "$SKILL_DIR/scripts/scaffold.py" apply --target . --use model=claude --use platform=github-actions --set language=zh-TW
```

`apply` lists the secrets to add. For Claude:

```bash
claude setup-token                       # prints a long-lived token for your subscription
gh secret set CLAUDE_CODE_OAUTH_TOKEN    # paste it when asked
```

With an Anthropic API key instead of a subscription, set only this secret:

```bash
gh secret set ANTHROPIC_API_KEY          # paste the key when asked
```

For Codex, add `OPENAI_API_KEY` as a repository or organization secret. With
`model=claude-or-codex`, set the repository variable `AI_REVIEW_MODEL` to `codex` to switch, and
unset it or set `claude` to switch back:

```bash
gh variable set AI_REVIEW_MODEL --body codex
```

To pin the Claude model and effort, add them when generating, or set repository variables, which
take precedence:

```bash
python3 "$SKILL_DIR/scripts/scaffold.py" apply --target . --use model=claude --use platform=github-actions --set claude_model=opus --set claude_effort=medium
gh variable set AI_REVIEW_CLAUDE_MODEL --body opus
gh variable set AI_REVIEW_CLAUDE_EFFORT --body medium
```

On each later push, the review replies to each of its own open threads that the push fixed, for
example `已在 <commit> 修正。` with `修正方式：…` when the fix differs from the suggestion, then
resolves the thread. Open findings that have an inline comment are not posted again. To leave
fixed threads for people to close, which does not change this, set:

```bash
gh variable set AI_REVIEW_RESOLVE_FIXED --body false
```

Commit the generated files with `.scaffolds/ai-code-review.json`. The workflow runs on the next
pull request that is opened, updated or marked ready for review. Draft pull requests are skipped.

Later:

```bash
python3 "$SKILL_DIR/scripts/scaffold.py" check --target .                   # lists hand edits
python3 "$SKILL_DIR/scripts/scaffold.py" apply --target . --use model=codex  # switch, keeps language
```

To review a branch locally, ask the agent to review it against the main branch; it writes
`review.json` and `review.md`.

## Security model

- **Untrusted input:** the diff, the code in the pull request, commit messages, and the model's
  output. The pull request title and body never reach the prompt.
- **Rules:** `.agents/skills/reviewing-pull-requests`, `.agents/ai-review`, `AGENTS.md` and
  `CLAUDE.md` are restored from the base branch before the model runs; the Claude action
  restores `.claude/` itself. The first pull request that adds the scaffold is reviewed with its
  own copy, because the base branch has none.
- **Permissions:** the review job has `contents: read` and `pull-requests: read`, and its
  checkout stores no credentials. The Claude step uses the workflow token instead of the GitHub
  app's token. Only the publish job can write: `pull-requests: write` to post, and `contents: write`
  because GitHub resolves a review thread only with it. That token could also push commits, so the
  job runs no model, stores no credentials in its checkout, and runs only code from the
  base branch. Until the base branch has the publisher, it posts nothing.
- **Instruction files:** `AGENTS.md`, `CLAUDE.md` and their local variants, at any depth, come from
  the base branch, and those the pull request adds are removed before the model runs. The diff is
  made with the base branch's `.gitattributes`, so it shows every text change.
- **Earlier findings:** `collect_earlier.py` runs only from the base branch, because a later step
  of the same job holds the model's secret. The publisher replies to and resolves only unresolved
  threads it posted itself, marked by a hidden comment from the workflow account, and only for
  commits of the pull request.
- **Model output:** `post_review.py` validates `review.json` again and rejects paths outside the
  repository. It neutralises `@mentions` and posts with event `COMMENT`, which never approves or
  blocks.
- **Secrets:** `CLAUDE_CODE_OAUTH_TOKEN`, `ANTHROPIC_API_KEY` and `OPENAI_API_KEY` live only in GitHub secrets. Pull
  requests from forks receive no secrets, so the review job skips them, as it skips drafts.
- **Claude's tools:** it writes only to `review-output/` and runs only `find_leftovers.py` and
  `validate_review.py` with fixed arguments, so it cannot change a script and then run it. It
  reads only the checkout, and `CLAUDE_CODE_SUBPROCESS_ENV_SCRUB` keeps the secret out of the
  commands it starts. `Agent` and `Workflow` are disabled: the Claude action stops at the first
  result, which can come before background agents finish.
- **Failed Claude runs:** the job log shows only counts and tool names, never message text or tool
  input, because the log of a public repository is public.
- **Who can still reach the secret:** anyone who can push a branch to the repository can edit the
  workflow itself, because GitHub runs the pull request's copy of it. Give push access only to
  people trusted with the secret.
- **Codex:** `codex-action` runs with `permission-profile: ":workspace"` (no network) and its
  default `drop-sudo` safety strategy.

## Evaluation

- **Behavior evals** (2026-12-24, sonnet as the agent): setup 12/25 without the skill and 25/25
  with it, including a request that names no AI account; review 23/37 without and 37/37 with, including a later push that resolves fixed findings and an
  AI agent with too many permissions in CI. Repeated runs vary: the clean change passed 3 of 4. Details are in
  `evals/setting-up-ai-code-review/baseline.md` and `evals/reviewing-pull-requests/baseline.md`.
- **Trigger evals:** 42 of 42 queries routed correctly over 3 runs each (20 for the setup skill,
  22 for the review skill).
- **Real-repo trial:** on a test pull request with two planted problems, an AI agent that could
  rewrite and run its own scripts and a shell injection, the generated Claude workflow reported
  both as blocking with inline comments. After a push that fixed one, it did not repeat the open
  one, and with `contents: write` it resolved the fixed one.

## Limitations

- Every run posts a new review. Open findings that have an inline comment are not repeated in it;
  findings listed only in the review body can appear again on a later push.
- A pull request that edits the generated workflow runs its own version of it. Review changes to
  `.github/workflows/ai-review-*.yml` by hand.
- Only GitHub has a CI adapter. Other code hosts use `local`.
- A pull request that changes the review rules is reviewed with the base branch's rules.
- The review of the pull request that adds the scaffold is not posted; it is in the run's summary
  and `ai-review` artifact.
- `codex-action` recommends running as the last step of a job; here the check and upload steps
  follow it.
