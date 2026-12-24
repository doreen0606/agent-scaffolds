#!/usr/bin/env python3
"""Create plugins/<name>/ from templates/plugin and list it in the marketplace.

The copy keeps every REPLACE ME placeholder, so ci/validate_plugins.py fails until the author has
written the evals, recorded the baseline, chosen adapter statuses and filled the README.

Usage: python3 scripts/new_plugin.py <name>       (lowercase words joined by hyphens)
"""
from __future__ import annotations

import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = ROOT / "templates" / "plugin"
TOKEN = "__PLUGIN__"
NAME = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
RESERVED = ("anthropic", "claude", "openai", "codex")


def fail(message: str) -> int:
    print(f"error: {message}", file=sys.stderr)
    return 2


def copy_template(dest: Path, name: str) -> None:
    for source in sorted(TEMPLATE.rglob("*")):
        if "__pycache__" in source.parts:
            continue
        target = dest / Path(str(source.relative_to(TEMPLATE)).replace(TOKEN, name))
        if source.is_dir():
            target.mkdir(parents=True, exist_ok=True)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(source.read_text(encoding="utf-8").replace(TOKEN, name), encoding="utf-8")
    # git keeps no empty folders, so create the ones the template needs but cannot ship
    scripts = dest / "skills" / f"setting-up-{name}" / "scripts"
    for folder in (scripts, dest / "core"):
        folder.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / "lib" / "scaffold.py", scripts / "scaffold.py")


def add_to_marketplace(name: str, description: str) -> None:
    path = ROOT / ".claude-plugin" / "marketplace.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["plugins"] = sorted(
        [p for p in data["plugins"] if p["name"] != name]
        + [{"name": name, "source": f"./plugins/{name}", "description": description}],
        key=lambda p: p["name"],
    )
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main(argv: list[str]) -> int:
    if len(argv) != 1 or argv[0].startswith("-"):
        print(__doc__)
        return 2
    name = argv[0]
    if not NAME.match(name) or len(name) > 48:
        return fail("name must be lowercase words joined by single hyphens, at most 48 chars")
    if any(word in name for word in RESERVED):
        return fail("a plugin name must not name a model or vendor; models are adapters")
    dest = ROOT / "plugins" / name
    if dest.exists():
        return fail(f"{dest.relative_to(ROOT)} already exists")
    copy_template(dest, name)
    meta = json.loads((dest / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    add_to_marketplace(name, meta["description"])
    print(f"Created plugins/{name}. Next, in this order (docs/product-standard.md):")
    print(f"  1. Write evals/setting-up-{name}/behavior-eval.json (3+ scenarios) and trigger-eval.json")
    print(f"  2. python3 ci/run_behavior_evals.py --skill setting-up-{name} --arm baseline; record baseline.md")
    print("  3. Define the ports and adapters in scaffold.json and adapters/, then the core")
    print("  4. Write the skills, re-run both arms, fill the README, run ci/validate_plugins.py")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
