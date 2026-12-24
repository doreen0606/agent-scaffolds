# Architecture

Every plugin has the same shape: a model-neutral **core**, a set of **ports**, and one or more
**adapters** per port. A setup skill recommends one adapter per port for the user's repository,
and a shared generator writes the result into it with a lock file.

## Contents

- [The shape of a plugin](#the-shape-of-a-plugin)
- [Patterns and what each one buys](#patterns-and-what-each-one-buys)
- [What goes where](#what-goes-where)
- [Deciding, or asking](#deciding-or-asking)
- [Generated copies, not live links](#generated-copies-not-live-links)
- [Adding a model, a platform or a plugin](#adding-a-model-a-platform-or-a-plugin)

## The shape of a plugin

```text
plugins/<plugin>/
├── scaffold.json ─────────────── ports, questions, defaults, core files, values
├── core/ ─────────────────────── model-neutral files copied into the target repo
│                                 (contracts, schemas, stdlib scripts)
├── skills/
│   ├── setting-up-<plugin>/ ──── inspects the repo, recommends, runs the generator
│   │   └── scripts/scaffold.py   identical copy of lib/scaffold.py
│   └── <runtime-skill>/ ──────── what the agent follows day to day (optional)
├── adapters/
│   ├── model/<id>/ ───────────── how one AI runtime loads and runs the core
│   └── platform/<id>/ ────────── where the workflow runs and publishes its result
├── evals/<skill>/ ────────────── trigger evals, behavior evals, baseline record
└── tests/ ────────────────────── unit tests for core scripts and every adapter
```

```text
                 ┌──────────────────────────────────────┐
                 │ core: rules, contracts, stdlib code  │
                 └───────┬──────────────────────┬───────┘
                         │ port: model          │ port: platform
              ┌──────────┼──────────┐    ┌──────┴────────┐
              ▼          ▼          ▼    ▼               ▼
           claude      codex     <next> github-actions  local
              │          │               │
              └────┬─────┘               │
                   ▼                     ▼
         writes the contract  ──▶  reads the contract, publishes
          (e.g. review.json)       (e.g. PR comments)
```

The core never names a model. CI enforces it: each model adapter lists its `markers`
(tool names, secret names, action names), and `ci/validate_plugins.py` fails if any marker
appears in `core/` or `skills/`.

## Patterns and what each one buys

| Pattern | Where | What it buys |
| --- | --- | --- |
| Ports and adapters | `scaffold.json` ports, `adapters/<port>/<id>/` | A new model or CI platform is a new folder; core, skills and other adapters stay unchanged |
| Strategy | one adapter chosen per port with `--use port=id` | The same plugin serves a Claude-only team and a Codex team; switching is one re-apply |
| Contract between stages | a schema file in `core/`, such as `review.schema.json` | The model's output is checked by code before anything acts on it, and every model produces the same shape |
| Template method | every workflow runs: gather input → judge (model) → write contract → validate → publish | Only the judge step needs a model; the others are deterministic and unit-tested |
| Builder | `lib/scaffold.py` assembles core + chosen adapters into the target | Users get exactly the files their choice needs, nothing for adapters they did not pick |
| Lock file | `.scaffolds/<plugin>.json` in the target | The generated copy is pinned to a plugin version; edits are detected; switching removes only untouched files |
| Least privilege by stage | adapters split jobs by permission | The model runs with read access; a separate deterministic step holds write access |

## What goes where

```text
Is it about WHAT the workflow decides or produces?
├─ yes ──▶ core/ or a runtime skill (no model names, no CI syntax)
└─ no ── Is it about HOW one AI runtime is invoked or finds files?
         ├─ yes ──▶ adapters/model/<id>/
         └─ no ── Is it about WHERE it runs or publishes?
                  ├─ yes ──▶ adapters/platform/<id>/
                  └─ no ──▶ the setup skill (how to choose), or it does not belong in the plugin
```

Deterministic work is code, not prompt: parsing diffs, validating output, posting comments,
writing files. A model is used only where judgement is needed, and its output crosses a
contract before code acts on it.

## Deciding, or asking

A user may say only "add AI review". Every plugin turns that into the same short path:

```text
for each port, in the order scaffold.json lists them
├─ the lock file records a choice ─────────▶ keep it
├─ `decided_by` holds (request or repo) ───▶ take that adapter, say what decided it
└─ nothing decides it ─────────────────────▶ ask `ask`, offer each adapter's `answer`,
                                             default first; write nothing until answered
          ▼
every port decided ──▶ plan ──▶ apply --use port=id ...
```

| Part | Lives in | Holds |
| --- | --- | --- |
| `questions.<port>.decided_by` | `scaffold.json` | the evidence that settles the port without asking |
| `questions.<port>.ask` | `scaffold.json` | the question, in words a user knows; the same sentence is in the README Decision path |
| `answer` | each `adapter.json` | the option this adapter adds to the question, so a new adapter needs no edit elsewhere |

A default is the answer offered first, never a decision: on a first run `scaffold.py apply` writes
nothing while a port has no `--use`, and prints the questions. Only ports are asked about; values
with a default are stated in the plan.

When a user can sensibly keep several options of one port side by side, that combination is its
own adapter with its own `answer`. Choosing a single option generates files for that option only.

## Generated copies, not live links

A target repository holds a generated copy of the plugin's files plus the lock file. CI in the
target reads those files directly, so it needs no access to this repository and does not change
when a plugin is released. Upgrading is re-running `apply` from the newer plugin; the diff shows
exactly what changed. `scaffold.py check` (or a CI step calling it) reports hand edits to
generated files.

## Adding a model, a platform or a plugin

- **A model or platform for an existing plugin:** add `adapters/<port>/<id>/adapter.json` and its
  files, a support-matrix row, a test, and a CHANGELOG entry. Status starts at `documented`
  and becomes `verified` only after an end-to-end run.
- **A new plugin:** `python3 scripts/new_plugin.py <name>` on a `plugin/<name>` branch, then
  follow [product-standard.md](product-standard.md).
- **A new agent for evals:** add a runner class to `ci/agents.py`.
