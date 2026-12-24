"""Builds a complete synthetic plugin in a temporary repo root, for validator and renderer tests."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
NAME = "demo-flow"

README = """# demo-flow

Demo workflow used by the framework tests.

## What it does

Writes a greeting file.

- **Use when:** a test needs a plugin
- **Not for:** anything real

## Architecture

```text
core/greeting.txt ──▶ port: model ──▶ alpha | beta
```

## Decision path

```text
Which runtime does the team run?
├─ alpha ──▶ model=alpha
├─ beta ───▶ model=beta
└─ gamma ──▶ model=gamma is unsupported
Where should it run?
├─ by hand ──▶ platform=here
└─ in CI ────▶ platform=ci
```

## Support matrix

| Port | Adapter | Status | Notes |
| --- | --- | --- | --- |
| model | alpha | verified | default |
| model | beta | documented | from docs |
| model | gamma | unsupported | no CI entry point |
| platform | here | verified | default |
| platform | ci | verified | in CI |

## Install

`./install.sh --target codex demo-flow`

## Usage

`python3 scripts/scaffold.py apply --target .`

## Security model

Writes one file, reads nothing untrusted.

## Evaluation

- **Behavior evals:** 3/3 with the skill, 1/3 without
- **Trigger evals:** 2/2
- **Real-repo trial:** none yet

## Limitations

- Demo only.
"""

SKILL = """---
name: setting-up-demo-flow
description: Sets up the demo flow in a repository by choosing a runtime adapter and generating a greeting file. Use when a framework test needs a plugin. Not for real repositories.
---

# Setting up demo-flow

Run `python3 scripts/scaffold.py options`, then `plan` and `apply`.
"""


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def write_json(path: Path, data) -> None:
    write(path, json.dumps(data, indent=2) + "\n")


def build_repo(root: Path) -> Path:
    """Create root/{lib,ci,.claude-plugin,plugins/demo-flow}; return the plugin folder."""
    shutil.copytree(REPO / "lib", root / "lib")
    write_json(root / ".claude-plugin" / "marketplace.json", {
        "name": "agent-scaffolds", "owner": {"name": "test"},
        "plugins": [{"name": NAME, "source": f"./plugins/{NAME}"}],
    })
    plugin = root / "plugins" / NAME
    write_json(plugin / ".claude-plugin" / "plugin.json", {
        "name": NAME, "version": "1.0.0", "description": "demo", "license": "MIT"})
    write(plugin / "CHANGELOG.md", "# Changelog\n\n## 1.0.0\n\n- first\n")
    write(plugin / "README.md", README)
    write_json(plugin / "scaffold.json", {
        "name": NAME,
        "ports": {"model": "which runtime reads the skill", "platform": "where it runs"},
        "defaults": {"model": "alpha", "platform": "here"},
        "questions": {
            "model": {"ask": "Which runtime does the team run?", "decided_by": "the request names a runtime"},
            "platform": {"ask": "Where should it run?", "decided_by": "the request names a place"}},
        "core": {"files": {"core/greeting.txt": "greeting.txt", "core/shared": ".agents/shared"}},
        "vars": {"who": {"description": "who to greet", "default": "world"}},
    })
    write(plugin / "core" / "greeting.txt", "hello {{scaffold.who}} ${{ github.token }}\n")
    write(plugin / "core" / "shared" / "rules.md", "rules\n")
    write_json(plugin / "adapters" / "model" / "alpha" / "adapter.json", {
        "status": "verified", "summary": "alpha runtime", "choose_when": "the team runs alpha",
        "answer": "We run alpha",
        "markers": ["ALPHA_TOKEN"], "files": {"run.yml": ".ci/alpha.yml"},
        "links": {".alpha/shared": ".agents/shared"}, "requires": {"secrets": ["ALPHA_TOKEN"]},
        "when": {"platform=ci": {"files": {"ci-job.yml": ".ci/alpha-job.yml"},
                                  "requires": {"variables": ["ALPHA_REGION"]}}},
    })
    write(plugin / "adapters" / "model" / "alpha" / "ci-job.yml", "job: alpha\n")
    for platform in ("here", "ci"):
        write_json(plugin / "adapters" / "platform" / platform / "adapter.json", {
            "status": "verified", "summary": f"run {platform}", "choose_when": f"you want {platform}",
            "answer": f"Run it {platform}"})
    write(plugin / "adapters" / "model" / "alpha" / "run.yml", "uses: alpha with ALPHA_TOKEN\n")
    write_json(plugin / "adapters" / "model" / "beta" / "adapter.json", {
        "status": "documented", "summary": "beta runtime", "choose_when": "the team runs beta",
        "answer": "We run beta",
        "files": {"run.yml": ".ci/beta.yml"},
    })
    write(plugin / "adapters" / "model" / "beta" / "run.yml", "uses: beta\n")
    write_json(plugin / "adapters" / "model" / "gamma" / "adapter.json", {
        "status": "unsupported", "summary": "gamma has no CI entry point", "choose_when": "never"})
    skill = plugin / "skills" / f"setting-up-{NAME}"
    write(skill / "SKILL.md", SKILL)
    (skill / "scripts").mkdir()
    shutil.copy2(REPO / "lib" / "scaffold.py", skill / "scripts" / "scaffold.py")
    evals = plugin / "evals" / f"setting-up-{NAME}"
    write_json(evals / "trigger-eval.json", [
        {"query": "set up the demo flow", "should_trigger": True},
        {"query": "write a poem", "should_trigger": False}])
    write_json(evals / "behavior-eval.json", [
        *({"query": f"q{i}", "expected_behavior": ["greeting.txt exists"]} for i in range(2)),
        {"query": "set it up", "undecided": True, "expected_behavior": ["no file is written"]}])
    write(evals / "baseline.md", "# Baseline\n\n## Scores\n\n| Date | Agent model | Baseline | Skill |\n"
          "| --- | --- | --- | --- |\n| 2026-12-24 | sonnet | 1/3 | 3/3 |\n")
    return plugin
