#!/usr/bin/env python3
"""Validate every plugin against the product standard (docs/product-standard.md).

Deterministic, no network, no secrets, so it gates every merge. Every rule is an error.

  marketplace   .claude-plugin/marketplace.json lists exactly the folders in plugins/
  manifest      plugin.json name, semver version, MIT license; CHANGELOG has that version
  readme        the fixed section outline, ASCII diagrams, a support row per adapter,
                no decision history and no placeholders
  ports         scaffold.json declares ports; each has at least one adapter with a valid status
  questions     every port has a question and what decides it, every selectable adapter an answer,
                and the README Decision path shows them all
  boundary      core/ and skills/ never name a model adapter's markers
  generator     skills/setting-up-<plugin>/scripts/scaffold.py equals lib/scaffold.py
  skills        frontmatter, body, trigger and behavior evals, baseline beats skill-less run

Usage: python3 ci/validate_plugins.py [--root DIR]     Exit 0 = valid, 1 = errors.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_skills import check_skill  # noqa: E402
from plugin_meta import (DIAGRAM_SECTIONS, README_SECTIONS, ROOT, Plugin, plugins,  # noqa: E402
                         read_json, readme_sections)
from report import Report  # noqa: E402

SEMVER = re.compile(r"^\d+\.\d+\.\d+$")
STATUSES = ("verified", "documented", "unsupported")
GLOBAL_MARKERS = ("mcp__", "claude-code-action", "codex-action")
PLACEHOLDERS = re.compile(r"REPLACE ME|\bTODO\b|__PLUGIN__|__SKILL__")
# Decision history belongs in commits and PRs; docs state the current design (docs/writing.md).
HISTORY = re.compile(
    r"\b(we decided|we switched|originally|used to|no longer|previously|for now|was replaced|"
    r"we chose to|at first)\b|原本|後來改|之前的版本|暫時|一開始",
    re.I,
)
INLINE_CODE = re.compile(r"`[^`]*`")
FENCE = re.compile(r"^```text\n.+?^```", re.M | re.S)
# A tag can be moved to other code; a full commit sha cannot. The comment names the release.
USES = re.compile(r"^\s*-?\s*uses:\s*(\S+)(.*)$", re.M)
PINNED = re.compile(r"^[\w.-]+/[\w./-]+@[0-9a-f]{40}$")
RELEASE_COMMENT = re.compile(r"^\s+#\s*v\d")


def text_files(folder: Path):
    for path in sorted(folder.rglob("*")):
        if path.is_file() and "fixtures" not in path.parts and "__pycache__" not in path.parts:
            try:
                yield path, path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue


def check_marketplace(root: Path, found: list[Plugin], report: Report) -> None:
    path = root / ".claude-plugin" / "marketplace.json"
    if not path.exists():
        report.error("marketplace", "missing .claude-plugin/marketplace.json")
        return
    data = read_json(path)
    listed = {entry.get("name"): entry for entry in data.get("plugins", [])}
    for plugin in found:
        entry = listed.pop(plugin.name, None)
        if entry is None:
            report.error("marketplace", f"plugins/{plugin.name} is not listed in marketplace.json")
        elif entry.get("source") != f"./plugins/{plugin.name}":
            report.error("marketplace", f"{plugin.name}: source must be ./plugins/{plugin.name}")
    for name in listed:
        report.error("marketplace", f"marketplace.json lists '{name}' but plugins/{name} does not exist")


def check_manifest(plugin: Plugin, report: Report) -> str:
    path = plugin.path / ".claude-plugin" / "plugin.json"
    if not path.exists():
        report.error(plugin.name, "missing .claude-plugin/plugin.json")
        return ""
    meta = read_json(path)
    if meta.get("name") != plugin.name:
        report.error(plugin.name, "plugin.json name must equal the folder name")
    version = meta.get("version", "")
    if not SEMVER.match(version):
        report.error(plugin.name, f"plugin.json version '{version}' is not MAJOR.MINOR.PATCH")
    if meta.get("license") != "MIT":
        report.error(plugin.name, "plugin.json license must be MIT")
    if not meta.get("description"):
        report.error(plugin.name, "plugin.json needs a description")
    changelog = plugin.path / "CHANGELOG.md"
    if not changelog.exists() or f"## {version}" not in changelog.read_text(encoding="utf-8"):
        report.error(plugin.name, f"CHANGELOG.md needs a '## {version}' entry")
    return version


def check_readme(plugin: Plugin, adapters: list[tuple[str, str, str]], report: Report) -> None:
    path = plugin.path / "README.md"
    if not path.exists():
        report.error(plugin.name, "missing README.md")
        return
    text = path.read_text(encoding="utf-8")
    if not text.startswith(f"# {plugin.name}\n"):
        report.error(plugin.name, f"README.md must start with '# {plugin.name}'")
    sections = readme_sections(text)
    present = [s for s in sections if s in README_SECTIONS]
    if present != list(README_SECTIONS):
        report.error(plugin.name, "README.md sections must be, in order: " + ", ".join(README_SECTIONS))
    for name in DIAGRAM_SECTIONS:
        if not FENCE.search(sections.get(name, "")):
            report.error(plugin.name, f"README '{name}' needs an ASCII diagram in a ```text block")
    matrix = sections.get("Support matrix", "")
    for port, adapter_id, status in adapters:
        row = rf"\|\s*`?{re.escape(port)}`?\s*\|\s*`?{re.escape(adapter_id)}`?\s*\|\s*{status}\s*\|"
        if not re.search(row, matrix):
            report.error(plugin.name, f"Support matrix needs the row | {port} | {adapter_id} | {status} |")
    check_prose(plugin.name, "README.md", text, report)


def check_prose(where: str, name: str, text: str, report: Report) -> None:
    """Flag placeholders and decision history; text quoted in `code` is an example, not prose."""
    for number, raw in enumerate(text.splitlines(), 1):
        line = INLINE_CODE.sub("", raw)
        if PLACEHOLDERS.search(line):
            report.error(where, f"{name}:{number} still has a template placeholder")
        match = HISTORY.search(line)
        if match:
            report.error(where, f"{name}:{number} '{match.group(0)}' reads as decision history; state the current design")


def check_ports(plugin: Plugin, report: Report) -> list[tuple[str, str, str]]:
    path = plugin.path / "scaffold.json"
    if not path.exists():
        report.error(plugin.name, "missing scaffold.json")
        return []
    manifest = read_json(path)
    if manifest.get("name") != plugin.name:
        report.error(plugin.name, "scaffold.json name must equal the folder name")
    ports = manifest.get("ports", {})
    if not ports:
        report.error(plugin.name, "scaffold.json must declare at least one port")
    for src in manifest.get("core", {}).get("files", {}):
        if not (plugin.path / src).exists():
            report.error(plugin.name, f"scaffold.json core names missing '{src}'")
    adapters = []
    for meta_path in sorted(plugin.path.glob("adapters/*/*/adapter.json")):
        port, adapter_id = meta_path.parent.parent.name, meta_path.parent.name
        meta = read_json(meta_path)
        where = f"{plugin.name}/adapters/{port}/{adapter_id}"
        if port not in ports:
            report.error(where, f"port '{port}' is not declared in scaffold.json")
        if meta.get("status") not in STATUSES:
            report.error(where, f"status must be one of {', '.join(STATUSES)}")
        for key in ("summary", "choose_when"):
            if not meta.get(key) or PLACEHOLDERS.search(meta.get(key, "")):
                report.error(where, f"adapter.json needs a real '{key}' (it feeds the decision path)")
        for condition, spec in [("", meta), *meta.get("when", {}).items()]:
            port_name, sep, other = condition.partition("=")
            if condition and (not sep or port_name not in ports or port_name == port):
                report.error(where, f"when '{condition}' must be OTHER_PORT=ADAPTER_ID")
            for src in spec.get("files", {}):
                if not (meta_path.parent / src).exists():
                    report.error(where, f"adapter.json names missing file '{src}'")
        adapters.append((port, adapter_id, meta.get("status", "")))
    for port in ports:
        ids = [a for p, a, _ in adapters if p == port]
        if not ids:
            report.error(plugin.name, f"port '{port}' has no adapter")
        default = manifest.get("defaults", {}).get(port)
        if default not in ids:
            report.error(plugin.name, f"defaults.{port} must name one of its adapters ({', '.join(ids)})")
    return adapters


def check_questions(plugin: Plugin, adapters: list[tuple[str, str, str]], report: Report) -> None:
    """The path a user without a stated preference is taken through (docs/architecture.md)."""
    manifest_path, readme = plugin.path / "scaffold.json", plugin.path / "README.md"
    if not manifest_path.exists():
        return
    manifest = read_json(manifest_path)
    questions = manifest.get("questions", {})
    path = readme_sections(readme.read_text(encoding="utf-8")).get("Decision path", "") if readme.exists() else ""
    for port in questions:
        if port not in manifest.get("ports", {}):
            report.error(plugin.name, f"questions.{port} names no port in scaffold.json")
    for port in manifest.get("ports", {}):
        question = questions.get(port, {})
        for key in ("ask", "decided_by"):
            if not question.get(key) or PLACEHOLDERS.search(question[key]):
                report.error(plugin.name, f"questions.{port} needs a real '{key}' (what to ask when the user gave no clue)")
        if question.get("ask") and question["ask"] not in path:
            report.error(plugin.name, f"Decision path must contain the question '{question['ask']}'")
    for port, adapter_id, status in adapters:
        if status == "unsupported":
            continue
        where = plugin.path / "adapters" / port / adapter_id / "adapter.json"
        answer = read_json(where).get("answer", "")
        if not answer or PLACEHOLDERS.search(answer):
            report.error(f"{plugin.name}/adapters/{port}/{adapter_id}",
                         "adapter.json needs a real 'answer' (the option a user picks when asked)")
        if not re.search(rf"\b{re.escape(port)}={re.escape(adapter_id)}(?![\w-])", path):
            report.error(plugin.name, f"Decision path must show {port}={adapter_id}")


def check_boundary(plugin: Plugin, report: Report) -> None:
    markers = set(GLOBAL_MARKERS)
    for meta_path in plugin.path.glob("adapters/*/*/adapter.json"):
        markers.update(read_json(meta_path).get("markers", []))
    for folder in ("core", "skills"):
        for path, text in text_files(plugin.path / folder):
            for marker in sorted(markers):
                if marker in text:
                    rel = path.relative_to(plugin.path)
                    report.error(plugin.name, f"{rel} names '{marker}'; model-specific detail belongs in an adapter")


def unpinned_actions(text: str) -> list[str]:
    """`uses:` references that are not a full commit sha followed by a `# vX` release comment."""
    found = []
    for match in USES.finditer(text):
        ref, rest = match.group(1), match.group(2)
        if ref.startswith(("./", "docker://")) or "/" not in ref:
            continue  # local and container actions; a bare word is not an action reference
        if not PINNED.match(ref) or not RELEASE_COMMENT.match(rest):
            found.append(ref)
    return found


def check_pinned_actions(where: str, files, report: Report, base: Path) -> None:
    for path, text in files:
        if path.suffix not in (".yml", ".yaml"):
            continue
        for ref in unpinned_actions(text):
            report.error(where, f"{path.relative_to(base)} uses '{ref}'; pin it to a full commit sha "
                                "with the release as a comment, e.g. owner/name@<40 hex> # v1.2.3")


def generated_files(plugin: Plugin):
    for folder in ("core", "adapters"):
        yield from text_files(plugin.path / folder)


def check_generator(root: Path, plugin: Plugin, report: Report) -> None:
    copy = plugin.path / "skills" / f"setting-up-{plugin.name}" / "scripts" / "scaffold.py"
    if not copy.exists():
        report.error(plugin.name, f"missing skills/setting-up-{plugin.name}/scripts/scaffold.py")
    elif copy.read_bytes() != (root / "lib" / "scaffold.py").read_bytes():
        report.error(plugin.name, f"{copy.relative_to(plugin.path)} differs from lib/scaffold.py; copy it again")


def validate(root: Path) -> Report:
    report = Report()
    found = plugins(root)
    check_marketplace(root, found, report)
    check_pinned_actions("repository", text_files(root / ".github"), report, root)
    for plugin in found:
        check_manifest(plugin, report)
        adapters = check_ports(plugin, report)
        check_readme(plugin, adapters, report)
        check_questions(plugin, adapters, report)
        check_boundary(plugin, report)
        check_pinned_actions(plugin.name, generated_files(plugin), report, plugin.path)
        check_generator(root, plugin, report)
        for skill in plugin.skills():
            check_skill(plugin, skill, report)
            check_prose(f"{plugin.name}/{skill.path.name}", "SKILL.md", skill.body, report)
    return report


def main(argv: list[str]) -> int:
    root = Path(argv[argv.index("--root") + 1]).resolve() if "--root" in argv else ROOT
    report = validate(root)
    count = len(plugins(root))
    print(f"Validated {count} plugin(s).")
    for error in report.errors:
        print(f"  ERROR: {error}")
    if report.errors:
        print(f"\n{len(report.errors)} problem(s). See docs/product-standard.md.")
        return 1
    print("All plugins meet the product standard.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
