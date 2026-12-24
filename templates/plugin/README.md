# __PLUGIN__

REPLACE ME: one paragraph on the workflow this plugin scaffolds. Every section below is required,
in this order; `python3 ci/validate_plugins.py` fails until each is filled. State the current
design as facts. Reasons belong in the Decision path; how the design changed belongs in commits.

## What it does

REPLACE ME: one sentence.

- **Use when:** REPLACE ME
- **Not for:** REPLACE ME

## Architecture

```text
REPLACE ME: the components and the data flow, for example

            core (model-neutral)
  ┌──────────────────────────────────┐
  │ skills/  contracts/  scripts/    │
  └───────────────┬──────────────────┘
        port: model       port: platform
     ┌─────┴─────┐        ┌─────┴─────┐
   claude      codex    local   github-actions
```

## Decision path

```text
REPLACE ME: the questions setting-up-__PLUGIN__ asks, in order, and the adapter each answer
leads to, for example

Which AI account will run this?
├─ Claude ──▶ model=claude
└─ OpenAI ──▶ model=codex
          ▼
Where should this run?
└─ by hand ──▶ platform=local
```

| Decision | Choice | Because | Trade-off |
| --- | --- | --- | --- |
| REPLACE ME | | | |

## Support matrix

| Port | Adapter | Status | Notes |
| --- | --- | --- | --- |
| model | claude | documented | REPLACE ME |
| model | codex | documented | REPLACE ME |
| platform | local | documented | REPLACE ME |

`verified`: run end to end. `documented`: follows the provider's docs, not yet run.
`unsupported`: listed so the gap is visible; the generator refuses it.

## Install

Claude Code:

```bash
/plugin marketplace add doreen0606/agent-scaffolds
/plugin install __PLUGIN__@agent-scaffolds
```

Codex, from a clone of this repository:

```bash
./install.sh --target codex __PLUGIN__
```

## Usage

REPLACE ME: complete commands a reader can paste, with the output they should expect.

## Security model

REPLACE ME: trust boundaries, which inputs are untrusted, the permissions each component holds,
and where secrets live.

## Evaluation

- **Behavior evals:** REPLACE ME (see evals/*/baseline.md)
- **Trigger evals:** REPLACE ME
- **Real-repo trial:** REPLACE ME

## Limitations

- REPLACE ME
