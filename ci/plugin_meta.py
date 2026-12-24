"""Shared helpers for reading plugins and their skills.

Dependency-free so CI needs only python3. The frontmatter parser handles the subset of YAML that
SKILL.md uses: `key: value` and folded or literal block scalars.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGINS_DIR = ROOT / "plugins"
SHARED_RENDERER = ROOT / "lib" / "scaffold.py"

# The fixed README outline every plugin follows, in this order (docs/product-standard.md).
README_SECTIONS = (
    "What it does",
    "Architecture",
    "Decision path",
    "Support matrix",
    "Install",
    "Usage",
    "Security model",
    "Evaluation",
    "Limitations",
)
DIAGRAM_SECTIONS = ("Architecture", "Decision path")

_FRONTMATTER = re.compile(r"^---\s*\n(.*?)\n---\s*\n?", re.S)
_KEY = re.compile(r"^([A-Za-z][\w-]*):\s*(.*)$")
_BLOCK_MARKERS = {">", ">-", ">+", "|", "|-", "|+"}


@dataclass(frozen=True)
class Skill:
    path: Path
    frontmatter: dict[str, str]
    body: str

    @property
    def name(self) -> str:
        return self.frontmatter.get("name", "")

    @property
    def description(self) -> str:
        return self.frontmatter.get("description", "")


@dataclass(frozen=True)
class Plugin:
    path: Path

    @property
    def name(self) -> str:
        return self.path.name

    def skill_folders(self) -> list[Path]:
        skills = self.path / "skills"
        return sorted(p for p in skills.iterdir() if p.is_dir()) if skills.is_dir() else []

    def skills(self) -> list[Skill]:
        return [s for s in (load_skill(p) for p in self.skill_folders()) if s is not None]

    def evals_dir(self, skill: str) -> Path:
        return self.path / "evals" / skill


def parse_frontmatter(text: str) -> tuple[dict[str, str], str] | None:
    """Return (frontmatter, body), or None when the file has no frontmatter block."""
    match = _FRONTMATTER.match(text)
    if not match:
        return None
    fields: dict[str, str] = {}
    key = None
    for line in match.group(1).split("\n"):
        top_level = _KEY.match(line) if not line.startswith((" ", "\t")) else None
        if top_level:
            key, value = top_level.group(1), top_level.group(2).strip()
            fields[key] = "" if value in _BLOCK_MARKERS else value.strip("\"'")
        elif key and line.strip():
            fields[key] = f"{fields[key]} {line.strip()}".strip()
    return fields, text[match.end():]


def load_skill(folder: Path) -> Skill | None:
    skill_md = folder / "SKILL.md"
    if not skill_md.is_file():
        return None
    parsed = parse_frontmatter(skill_md.read_text(encoding="utf-8"))
    if parsed is None:
        return Skill(folder, {}, "")
    return Skill(folder, *parsed)


def plugins(root: Path = ROOT) -> list[Plugin]:
    folder = root / "plugins"
    return sorted((Plugin(p) for p in folder.iterdir() if p.is_dir()), key=lambda p: p.name) if folder.is_dir() else []


def find_skill(name: str, root: Path = ROOT) -> tuple[Plugin, Skill]:
    """Locate a skill by name across all plugins. Raises ValueError with the known names."""
    known = {}
    for plugin in plugins(root):
        for skill in plugin.skills():
            known[skill.name] = (plugin, skill)
    if name not in known:
        raise ValueError(f"unknown skill '{name}'; available: {', '.join(sorted(known)) or 'none'}")
    return known[name]


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def readme_sections(text: str) -> dict[str, str]:
    """Map each `## Heading` to the text under it, in document order."""
    sections: dict[str, str] = {}
    current = None
    for line in text.splitlines():
        if line.startswith("## "):
            current = line[3:].strip()
            sections[current] = ""
        elif current is not None:
            sections[current] += line + "\n"
    return sections
