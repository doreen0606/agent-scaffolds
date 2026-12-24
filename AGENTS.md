# agent-scaffolds: instructions for agents

This repository is a marketplace of workflow scaffolds. Each plugin in `plugins/` recommends an
architecture for another repository and generates it. Read `docs/architecture.md` before changing
a plugin, and `docs/product-standard.md` before calling one finished.

## Creating or changing a plugin

Load the `creating-scaffolds` skill (`.agents/skills/creating-scaffolds/SKILL.md`) and follow it.
It applies to new plugins, new adapters and architecture changes. In short:

- Work on a `plugin/<name>` branch. `main` holds the framework and reviewed plugins only.
  Never merge; open a pull request.
- Find the ports first; a model or CI platform is always an adapter, never core.
- Write evals and run the baseline before any SKILL.md text.
- Model, tool, action and secret names appear only under `adapters/`.
- Pin every GitHub Action to a full commit sha with a `# vX.Y.Z` comment, in templates and in
  this repository's workflows. Resolve the sha from the action's own release tag.
  Dependabot opens pull requests for security advisories only; the weekly
  `action-deprecations` workflow keeps one issue listing deprecated actions and their latest release.

## Checks

Run before reporting work as done:

```bash
python3 ci/validate_plugins.py
python3 -m unittest discover -s tests
for p in plugins/*/; do python3 -m unittest discover -s "$p/tests"; done
node --test plugins/*/**/templates/tests/*.test.mjs   # plugins that ship JS or TS templates
```

Template files a plugin generates live in `templates/` under `core/` or the adapter that owns
them, with their tests in `templates/tests/`, laid out as they land in the target repository.

After changing `lib/scaffold.py`, copy it to every `plugins/*/skills/setting-up-*/scripts/` in
the same commit.

## Writing

Follow `docs/writing.md`: current design as fact, one term per concept, no placeholders, complete
commands. This is a public repository: never name private or internal sources, people or
repositories, and fixtures use obviously fake values.

## Commits

Conventional commits in lowercase (`feat: add ...`), one logical change each.
