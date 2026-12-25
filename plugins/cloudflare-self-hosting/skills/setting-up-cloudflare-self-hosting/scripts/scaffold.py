#!/usr/bin/env python3
"""Render a plugin's scaffold into a target repository.

Every plugin ships an identical copy of this file at
skills/setting-up-<plugin>/scripts/scaffold.py (CI compares each copy with lib/scaffold.py).
It reads the plugin's scaffold.json and adapters/<port>/<id>/adapter.json files.

  options                                  list every port's adapters and when to choose each
  plan  --target DIR [--use PORT=ID] [--set KEY=VALUE]   show what apply would write
  apply --target DIR [--use PORT=ID] [--set KEY=VALUE] [--force]
  check --target DIR                       report generated files edited since the last apply

apply records what it wrote in DIR/.scaffolds/<plugin>.json. plan and apply start from the
adapters and values recorded there, so re-running apply after an upgrade keeps the earlier
choices; --use and --set override them. On the first run every port must be decided with --use:
plan marks an undecided port and shows the default for it, and apply refuses to write, printing the
question from scaffold.json "questions" and each adapter's "answer". Choosing another adapter removes the files only the old
adapter needed, unless they were edited by hand.
An adapter's "when" block adds files, links or requirements only when another port uses a given
adapter, for example {"platform=github-actions": {"files": {...}}}.
Every path is checked before anything is written: the target repository and its lock file are untrusted,
so a path that leads outside DIR, directly or through a linked folder, is bad input.
Text files may contain {{scaffold.KEY}} placeholders; nothing else is substituted, so
GitHub Actions ${{ ... }} expressions pass through unchanged.

Standard library only. Exit codes: 0 ok, 1 drift or conflict, 2 bad input.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

STATUSES = ("verified", "documented", "unsupported")
LOCK_DIR = ".scaffolds"
PLACEHOLDER = re.compile(r"\{\{scaffold\.([a-z][a-z0-9_]*)\}\}")
SKIP_NAMES = {"__pycache__", ".DS_Store"}


class ScaffoldError(Exception):
    """Bad manifest or bad input; reported without a traceback."""


@dataclass(frozen=True)
class Adapter:
    port: str
    id: str
    path: Path
    meta: dict

    @property
    def status(self) -> str:
        return self.meta.get("status", "")


@dataclass
class Plan:
    plugin: str
    version: str
    adapters: dict[str, Adapter]
    values: dict[str, str]
    files: dict[str, tuple[Path, bytes]] = field(default_factory=dict)
    links: dict[str, str] = field(default_factory=dict)
    undecided: tuple[str, ...] = ()   # ports filled from the defaults because nobody chose
    questions: tuple[str, ...] = ()   # what to ask for each undecided port


def plugin_root() -> Path:
    # skills/setting-up-<plugin>/scripts/scaffold.py -> plugin root; resolve() follows install symlinks
    return Path(__file__).resolve().parents[3]


def read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ScaffoldError(f"cannot read {path}: {exc}") from exc


def load_adapters(root: Path, ports: dict) -> dict[str, dict[str, Adapter]]:
    found: dict[str, dict[str, Adapter]] = {port: {} for port in ports}
    for meta_path in sorted(root.glob("adapters/*/*/adapter.json")):
        meta = read_json(meta_path)
        port, adapter_id = meta_path.parent.parent.name, meta_path.parent.name
        if port not in found:
            raise ScaffoldError(f"{meta_path}: port '{port}' is not declared in scaffold.json")
        found[port][adapter_id] = Adapter(port, adapter_id, meta_path.parent, meta)
    return found


def choose(manifest: dict, adapters: dict[str, dict[str, Adapter]], uses: list[str],
           recorded: dict | None = None) -> dict[str, Adapter]:
    picked = {**manifest.get("defaults", {}), **(recorded or {})}
    for use in uses:
        port, sep, adapter_id = use.partition("=")
        if not sep or port not in adapters:
            raise ScaffoldError(f"--use {use}: expected PORT=ID with PORT one of {', '.join(adapters)}")
        picked[port] = adapter_id
    chosen = {}
    for port, options in adapters.items():
        adapter_id = picked.get(port)
        if adapter_id not in options:
            raise ScaffoldError(f"port '{port}' needs an adapter; choose one of {', '.join(options)} with --use {port}=ID")
        adapter = options[adapter_id]
        if adapter.status == "unsupported":
            raise ScaffoldError(f"{port}={adapter_id} is marked unsupported: {adapter.meta.get('summary', '')}")
        chosen[port] = adapter
    return chosen


def undecided_ports(ports: dict, uses: list[str], recorded: dict) -> tuple[str, ...]:
    """Ports that neither --use nor the lock file decides, in the order scaffold.json lists them."""
    named = {use.partition("=")[0] for use in uses}
    return tuple(port for port in ports if port not in named and port not in recorded)


def ordered_options(manifest: dict, port: str, options: dict[str, Adapter]) -> list[Adapter]:
    """The port's adapters with the default first, which is the order to offer them in."""
    default = manifest.get("defaults", {}).get(port)
    return sorted(options.values(), key=lambda adapter: adapter.id != default)


def question_for(manifest: dict, port: str, options: dict[str, Adapter]) -> str:
    """The question for one port and the --use flag each answer leads to; unsupported ones are left out."""
    ask = manifest.get("questions", {}).get(port, {}).get("ask") or manifest["ports"][port]
    lines = [f"{port}: {ask}"]
    for adapter in ordered_options(manifest, port, options):
        if adapter.status != "unsupported":
            answer = adapter.meta.get("answer") or adapter.meta.get("choose_when", adapter.id)
            lines.append(f"  - {answer} ──▶ --use {port}={adapter.id} ({adapter.status})")
    return "\n".join(lines)


def active_specs(adapter: Adapter, chosen: dict[str, Adapter]) -> list[dict]:
    """The adapter's own spec plus every "when" block whose condition the other choices meet."""
    specs = [adapter.meta]
    for condition, spec in adapter.meta.get("when", {}).items():
        port, _, other = condition.partition("=")
        if port in chosen and chosen[port].id == other:
            specs.append(spec)
    return specs


def collect_values(manifest: dict, chosen: dict[str, Adapter], sets: list[str],
                   recorded: dict | None = None) -> dict[str, str]:
    declared = dict(manifest.get("vars", {}))
    for adapter in chosen.values():
        declared.update(adapter.meta.get("vars", {}))
    values = {k: v["default"] for k, v in declared.items() if "default" in v}
    values.update({k: v for k, v in (recorded or {}).items() if k in declared})
    for item in sets:
        key, sep, value = item.partition("=")
        if not sep or key not in declared:
            raise ScaffoldError(f"--set {item}: known keys are {', '.join(sorted(declared)) or 'none'}")
        values[key] = value
    missing = sorted(k for k in declared if k not in values)
    if missing:
        raise ScaffoldError("set these values with --set KEY=VALUE: " + ", ".join(
            f"{k} ({declared[k].get('description', '')})" for k in missing))
    return values


def expand(source: Path, dest: str) -> list[tuple[Path, str]]:
    if not source.exists():
        raise ScaffoldError(f"manifest names a missing file: {source}")
    if source.is_file():
        return [(source, dest)]
    pairs = []
    for path in sorted(source.rglob("*")):
        rel = path.relative_to(source)
        if path.is_file() and not SKIP_NAMES.intersection(rel.parts):
            pairs.append((path, f"{dest}/{rel.as_posix()}"))
    return pairs


def render(data: bytes, values: dict[str, str], source: Path) -> bytes:
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return data
    def substitute(match: re.Match) -> str:
        key = match.group(1)
        if key not in values:
            raise ScaffoldError(f"{source}: unknown placeholder {{{{scaffold.{key}}}}}")
        return values[key]
    return PLACEHOLDER.sub(substitute, text).encode("utf-8")


def build_plan(root: Path, uses: list[str], sets: list[str], target: Path | None = None) -> Plan:
    manifest = read_json(root / "scaffold.json")
    plugin_meta = read_json(root / ".claude-plugin" / "plugin.json")
    adapters = load_adapters(root, manifest.get("ports", {}))
    lock = read_lock(target, manifest["name"]) if target else {}
    recorded = {p: a for p, a in lock.get("adapters", {}).items() if a in adapters.get(p, {})}
    chosen = choose(manifest, adapters, uses, recorded)
    values = collect_values(manifest, chosen, sets, lock.get("values"))
    undecided = undecided_ports(manifest.get("ports", {}), uses, recorded)
    plan = Plan(manifest["name"], plugin_meta.get("version", ""), chosen, values, undecided=undecided,
                questions=tuple(question_for(manifest, port, adapters[port]) for port in undecided))
    sources = [(root, manifest.get("core", {}))] + [
        (a.path, spec) for a in chosen.values() for spec in active_specs(a, chosen)]
    for base, spec in sources:
        for src, dest in spec.get("files", {}).items():
            for path, target in expand(base / src, dest):
                if target in plan.files:
                    raise ScaffoldError(f"two components write {target}")
                plan.files[target] = (path, render(path.read_bytes(), values, path))
        plan.links.update(spec.get("links", {}))
    return plan


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def contained(target: Path, dest: str) -> Path:
    """target/dest, refused when it leads outside target. The last part may itself be a link."""
    path = target / dest
    try:
        inside = ".." not in Path(dest).parts and path.parent.resolve().is_relative_to(target.resolve())
    except (OSError, RuntimeError) as exc:  # a link loop
        raise ScaffoldError(f"cannot resolve {dest}: {exc}") from exc
    if not inside or path == target:
        raise ScaffoldError(f"{dest} leads outside {target}; nothing was changed. "
                            f"Check {LOCK_DIR}/ and the linked folders of the target")
    return path


def is_unedited(path: Path, recorded: str | None) -> bool:
    """True for a regular file that still has the recorded content; a link was put there by someone else."""
    return not path.is_symlink() and path.is_file() and digest(path.read_bytes()) == recorded


def lock_path(target: Path, plugin: str) -> Path:
    path = contained(target, f"{LOCK_DIR}/{plugin}.json")
    if path.is_symlink():
        raise ScaffoldError(f"{path} is a link and could lead outside {target}; replace it with a regular file")
    return path


def read_lock(target: Path, plugin: str) -> dict:
    path = lock_path(target, plugin)
    return read_json(path) if path.exists() else {"files": {}, "links": {}}


def print_choices(plan: Plan) -> None:
    for port, adapter in plan.adapters.items():
        print(f"{port:<10} {adapter.id} ({adapter.status}) - {adapter.meta.get('summary', '')}")
        if adapter.status == "documented":
            print(f"{'':<10} written from the provider's docs and not yet run; expect to adjust it")
    needs = [(a.id, kind, name) for a in plan.adapters.values()
             for spec in active_specs(a, plan.adapters)
             for kind, names in spec.get("requires", {}).items() for name in names]
    if needs:
        print("\nBefore the first run, add:")
        for adapter_id, kind, name in needs:
            print(f"  {kind[:-1] if kind.endswith('s') else kind} {name}  (for {adapter_id})")


def cmd_options(root: Path) -> int:
    manifest = read_json(root / "scaffold.json")
    adapters = load_adapters(root, manifest.get("ports", {}))
    for port, about in manifest.get("ports", {}).items():
        print(f"{port}: {about}")
        question = manifest.get("questions", {}).get(port, {})
        if question:
            print(f"  decided by: {question.get('decided_by', '')}")
            print(f"  otherwise ask: {question.get('ask', '')}")
        for adapter in ordered_options(manifest, port, adapters[port]):
            mark = " (default)" if manifest.get("defaults", {}).get(port) == adapter.id else ""
            print(f"  {adapter.id}{mark} [{adapter.status}] {adapter.meta.get('summary', '')}")
            if adapter.meta.get("answer") and adapter.status != "unsupported":
                print(f"      answer: {adapter.meta['answer']}")
            print(f"      choose when: {adapter.meta.get('choose_when', '')}")
            for kind, names in adapter.meta.get("requires", {}).items():
                print(f"      requires {kind}: {', '.join(names)}")
            for condition, spec in adapter.meta.get("when", {}).items():
                for kind, names in spec.get("requires", {}).items():
                    print(f"      with {condition}, requires {kind}: {', '.join(names)}")
    return 0


def changes(plan: Plan, target: Path, force: bool) -> tuple[list[str], list[str], list[str]]:
    """Return (writes, removals, conflicts) for applying plan to target."""
    lock = read_lock(target, plan.plugin)
    writes, removals, conflicts = [], [], []
    for link in plan.links:
        contained(target, link)
    for dest, (_, data) in plan.files.items():
        path = contained(target, dest)
        if path.is_file() and path.read_bytes() == data:
            continue
        recorded = lock["files"].get(dest)
        if os.path.lexists(path) and not force and not is_unedited(path, recorded):
            conflicts.append(dest)
        else:
            writes.append(dest)
    for dest, recorded in lock["files"].items():
        path = contained(target, dest)
        if dest in plan.files or not path.is_file():
            continue
        if force or is_unedited(path, recorded):
            removals.append(dest)
        else:
            conflicts.append(dest)
    return writes, removals, conflicts


def print_questions(plan: Plan) -> None:
    print(f"\nUndecided: {', '.join(plan.undecided)}. Ask the user, then pass the answer with --use:")
    for question in plan.questions:
        print(question)


def cmd_plan(plan: Plan, target: Path, apply: bool, force: bool) -> int:
    if apply and plan.undecided:
        print("Nothing was written: the first apply needs a choice for every port.")
        print_questions(plan)
        return 2
    print_choices(plan)
    if plan.undecided:
        print_questions(plan)
    writes, removals, conflicts = changes(plan, target, force)
    print(f"\n{'Writing' if apply else 'Would write'} {len(writes)} file(s), "
          f"{'removing' if apply else 'would remove'} {len(removals)} in {target}")
    for dest in writes:
        print(f"  + {dest}")
    for dest in removals:
        print(f"  - {dest}")
    if conflicts:
        print("\nThese files exist and were not written by this scaffold, or were edited after it:")
        for dest in conflicts:
            print(f"  ! {dest}")
        print("Move your changes aside, or pass --force to overwrite them.")
        return 1
    if not apply:
        return 0
    for dest in writes:
        source, data = plan.files[dest]
        path = target / dest
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.is_symlink():  # --force: replace the link, not the file it points to
            path.unlink()
        path.write_bytes(data)
        if os.access(source, os.X_OK):
            path.chmod(path.stat().st_mode | 0o111)
    for dest in removals:
        (target / dest).unlink()
    for link, points_to in plan.links.items():
        path = target / link
        if path.is_symlink() or path.exists():
            if not path.is_symlink():
                print(f"  ! {link} exists and is not a link; left unchanged")
                continue
            path.unlink()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.symlink_to(os.path.relpath(target / points_to, path.parent))
    lock = {
        "plugin": plan.plugin,
        "version": plan.version,
        "adapters": {port: a.id for port, a in plan.adapters.items()},
        "values": plan.values,
        "files": {dest: digest(data) for dest, (_, data) in sorted(plan.files.items())},
        "links": dict(sorted(plan.links.items())),
    }
    lock_file = lock_path(target, plan.plugin)
    lock_file.parent.mkdir(parents=True, exist_ok=True)
    lock_file.write_text(json.dumps(lock, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"\nRecorded in {lock_file.relative_to(target)}. Commit it with the generated files.")
    return 0


def cmd_check(target: Path, plugin: str) -> int:
    if not lock_path(target, plugin).exists():
        print(f"no {LOCK_DIR}/{plugin}.json in {target}; run apply first", file=sys.stderr)
        return 2
    lock = read_lock(target, plugin)
    problems = []
    for dest, recorded in lock["files"].items():
        path = contained(target, dest)
        if not path.is_file():
            problems.append(f"missing  {dest}")
        elif digest(path.read_bytes()) != recorded:
            problems.append(f"edited   {dest}")
    for link, points_to in lock["links"].items():
        path = contained(target, link)
        if not path.is_symlink() or path.resolve() != (target / points_to).resolve():
            problems.append(f"link     {link} should point to {points_to}")
    for line in problems:
        print(line)
    if problems:
        print(f"\nRe-run apply from {plugin} {lock.get('version', '')} to restore them, "
              "or change the plugin instead of the generated copy.")
        return 1
    print(f"{plugin} {lock.get('version', '')}: {len(lock['files'])} file(s) match the scaffold")
    return 0


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("options", help="list adapters and when to choose each")
    for name in ("plan", "apply"):
        p = sub.add_parser(name)
        p.add_argument("--target", type=Path, required=True)
        p.add_argument("--use", action="append", default=[], metavar="PORT=ID")
        p.add_argument("--set", action="append", default=[], metavar="KEY=VALUE")
        p.add_argument("--force", action="store_true", help="overwrite edited or foreign files")
    check = sub.add_parser("check")
    check.add_argument("--target", type=Path, required=True)
    return parser.parse_args(argv)


def main(argv: list[str], root: Path | None = None) -> int:
    args = parse_args(argv)
    root = root or plugin_root()
    try:
        if args.command == "options":
            return cmd_options(root)
        target = args.target.resolve()
        if not target.is_dir():
            raise ScaffoldError(f"--target {args.target} is not a directory")
        if args.command == "check":
            return cmd_check(target, read_json(root / "scaffold.json")["name"])
        plan = build_plan(root, args.use, args.set, target)
        return cmd_plan(plan, target, apply=args.command == "apply", force=args.force)
    except ScaffoldError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
