# agent-scaffolds

Workflow scaffolds for AI agents that work with any model. Each plugin looks at your
repository, recommends an architecture with the reasons and trade-offs, and generates the files.
Claude, Codex and other runtimes are adapters, so switching models means picking another adapter.
The core never changes.

## How a scaffold works

```text
  you ──▶ "set up <workflow> in this repo"
            │
            ▼
  setting-up-<plugin> skill
    1. inspects the repo (runtimes, CI, existing files)
    2. scaffold.py options ──▶ adapters per port, with status and "choose when"
    3. decides one adapter per port from your request and repo,
       and asks you about any port they do not settle
    4. scaffold.py plan ──▶ you approve ──▶ scaffold.py apply
            │
            ▼
  your repo
    ├── generated files (core + the adapters you chose)
    └── .scaffolds/<plugin>.json   version, choices, file hashes
```

## Architecture

```text
             ┌──────────────────────────────────────────┐
             │ core: rules, contracts, stdlib scripts   │  no model names (CI enforced)
             └────────┬───────────────────────┬─────────┘
                      │ port: model           │ port: platform
          ┌───────────┼───────────┐     ┌─────┴──────────┐
          ▼           ▼           ▼     ▼                ▼
       claude       codex      <next>  github-actions   local
```

Patterns, the rules for what goes where, and how to add a model or platform:
[docs/architecture.md](docs/architecture.md).

## Plugins

| Plugin | Scaffolds | Models | Platforms |
| --- | --- | --- | --- |

Plugins are built on their own branches and listed here once they pass
[the product standard](docs/product-standard.md) and are merged.

## Install

**Claude Code**, through the marketplace:

```bash
/plugin marketplace add doreen0606/agent-scaffolds
/plugin install <plugin>@agent-scaffolds
```

**Codex**, or local development, from a clone:

```bash
git clone https://github.com/doreen0606/agent-scaffolds.git
cd agent-scaffolds
./install.sh --target codex            # links skills into ~/.agents/skills
./install.sh --target claude <plugin>  # links skills into ~/.claude/skills
```

Then ask the agent to set up the workflow in your repository. The setup skill explains its
recommendation and shows the plan before it writes anything.

## Build a plugin

```bash
git switch -c plugin/<name>
python3 scripts/new_plugin.py <name>
```

Agents working in this repository load the `creating-scaffolds` skill
(`.agents/skills/creating-scaffolds/`, linked from `.claude/skills/`) through `AGENTS.md` and
`CLAUDE.md`. `ci/validate_plugins.py` fails until a plugin has:

- its ports and adapters
- a README with Architecture and Decision path diagrams
- a support row per adapter
- evals whose latest score beats the skill-less baseline

See [docs/product-standard.md](docs/product-standard.md) and
[docs/eval-guide.md](docs/eval-guide.md).

## Repository layout

```text
.claude-plugin/marketplace.json   plugin list for Claude Code
plugins/<plugin>/                 one product each (see docs/architecture.md)
lib/scaffold.py                   the generator every plugin ships a copy of
templates/plugin/                 starting point for new_plugin.py
ci/                               validator, release gate, eval runners
.agents/skills/creating-scaffolds the authoring rules agents follow here
docs/                             architecture, product standard, evals, writing
```

## License

[MIT](LICENSE)
