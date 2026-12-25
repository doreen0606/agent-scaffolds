#!/usr/bin/env python3
"""Audit a Cloudflare Workers repo for safe one-click (Deploy to Cloudflare) self-hosting.

  python3 scripts/audit_deploy_readiness.py <repo-dir> [--json]

Prints one line per check: FAIL (must fix before publishing the button), WARN (should fix),
PASS. Exit 1 if any FAIL. Deterministic, read-only, no network. Python 3.9+, stdlib only.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from dataclasses import dataclass, asdict
from pathlib import Path

WRANGLER_FILES = ("wrangler.toml", "wrangler.jsonc", "wrangler.json")
SOURCE_SUFFIXES = {".ts", ".js", ".mjs", ".tsx", ".jsx"}
SKIP_DIRS = {"node_modules", ".git", "dist", ".wrangler", ".wrangler-config", "build", ".claude"}
DEPLOY_BUTTON = "deploy.workers.cloudflare.com"
SECRET_NAME = re.compile(r"(KEY|SECRET|TOKEN|PASSWORD|PASSWD|PRIVATE|CREDENTIAL)", re.I)
# A 32+ char hex/base64 literal assigned to a secret-looking identifier is almost always a leak.
HARDCODED_SECRET = re.compile(
    r"""(?ix)\b\w*(key|secret|token|password)\w*\s*[:=]\s*["'`](?=[^"'`]*\d)(?=[^"'`]*[a-z])([A-Za-z0-9+=_\-][A-Za-z0-9+/=_\-]{31,})["'`]"""
)
TEST_FILE = re.compile(r"(^|/)(tests?|__tests__|e2e|fixtures)/|\.(test|spec|selfcheck)\.[cm]?[jt]sx?$")
BYPASS_FLAGS = {"LOCAL_DEV_MODE", "DEMO_MODE"}
# Names of functions that run the Access check; templates and taiwan-fin-hub both use one of these.
# A call, or middleware registered with .use(); an import alone does not protect anything.
GATE_CALL = re.compile(r"\b(accessGate|verifyAccessRequest|verifyAccessIdentity)\s*\(|\.use\([^)]*\baccessMiddleware\b")
ENV_REFERENCE = re.compile(r"\benv\.([A-Z][A-Z0-9_]{2,})\b")
MAX_SOURCE_BYTES = 2_000_000  # skip generated bundles; they are not hand-maintained source


@dataclass(frozen=True)
class Finding:
    level: str  # FAIL | WARN | PASS
    check: str
    detail: str


def is_repo_file(repo: Path, path: Path) -> bool:
    """False for a link that leads out of the repository: the audited repository is untrusted."""
    try:
        return path.resolve().is_relative_to(repo.resolve()) and path.is_file()
    except (OSError, RuntimeError):  # a link loop
        return False


def read(repo: Path, path: Path) -> str:
    if not is_repo_file(repo, path):
        return ""
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ""


def strip_jsonc(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    text = re.sub(r'(?m)^\s*//.*$|(?<=[,{\[\s])//[^"\n]*$', "", text)
    return re.sub(r",(\s*[}\]])", r"\1", text)


def source_files(repo: Path) -> list[Path]:
    files = []
    for path in repo.rglob("*"):
        if any(part in SKIP_DIRS for part in path.relative_to(repo).parts):
            continue
        if path.suffix in SOURCE_SUFFIXES and is_repo_file(repo, path) and path.stat().st_size < MAX_SOURCE_BYTES:
            files.append(path)
    return files


def tracked_files(repo: Path) -> set[str] | None:
    try:
        result = subprocess.run(["git", "-C", str(repo), "ls-files"], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return set(result.stdout.splitlines()) if result.returncode == 0 else None


def check_wrangler(repo: Path) -> list[Finding]:
    found = [repo / name for name in WRANGLER_FILES if is_repo_file(repo, repo / name)]
    if not found:
        return [Finding("FAIL", "wrangler-config", "no wrangler.toml/jsonc/json at the repo root; the button needs one")]
    config = found[0]
    text = read(repo, config)
    findings = []
    is_toml = config.suffix == ".toml"
    for key in ("account_id", "database_id"):
        pattern = rf"(?m)^\s*{key}\s*=" if is_toml else rf'"{key}"\s*:'
        if re.search(pattern, text):
            findings.append(Finding("FAIL", "no-resource-ids",
                                    f"{config.name} sets {key}; deployers get their own resources, so omit it "
                                    "(keep yours in a gitignored wrangler.private.toml)"))
    kv_id = r'(?ms)^\s*\[\[kv_namespaces\]\][^\[]*?^\s*id\s*=' if is_toml else r'"kv_namespaces"[^\]]*"id"\s*:'
    if re.search(kv_id, text):
        findings.append(Finding("FAIL", "no-resource-ids", f"{config.name} hard-codes a KV namespace id; omit it"))
    vars_block = re.search(r"(?ms)^\s*\[vars\](.*?)(^\s*\[|\Z)", text) if is_toml else re.search(r'"vars"\s*:\s*\{([^}]*)\}', text)
    if vars_block:
        for name in re.findall(r'(?m)^\s*"?([A-Za-z_][A-Za-z0-9_]*)"?\s*[=:]', vars_block.group(1)):
            if SECRET_NAME.search(name):
                findings.append(Finding("FAIL", "secrets-not-vars",
                                        f"{name} is a plain [vars] entry; secrets must be Worker secrets described in package.json"))
            if name in BYPASS_FLAGS:
                findings.append(Finding("FAIL", "no-bypass-flags",
                                        f"{name} is set in [vars]; it would ship to every deployed copy. Keep it in .dev.vars only"))
    if re.search(r"(?m)^\s*preview_urls\s*=\s*false" if is_toml else r'"preview_urls"\s*:\s*false', text) is None:
        findings.append(Finding("WARN", "preview-urls", "set preview_urls = false; preview hostnames may sit outside the Access app"))
    if re.search(r"(?m)^\s*routes?\s*=|\"routes?\"\s*:", text):
        findings.append(Finding("WARN", "routes", "routes/route bind to YOUR zone and will fail in a deployer's account"))
    if not findings or all(f.level == "WARN" for f in findings):
        findings.append(Finding("PASS", "wrangler-config", f"{config.name} has no account-specific ids or plain-text secrets"))
    return findings


def check_bindings_described(repo: Path, secrets: tuple[set[str], set[str]]) -> list[Finding]:
    required, referenced = secrets
    package = repo / "package.json"
    if not is_repo_file(repo, package):
        return [Finding("FAIL", "binding-descriptions", "no package.json; the deploy form reads cloudflare.bindings from it")]
    try:
        bindings = json.loads(read(repo, package)).get("cloudflare", {}).get("bindings", {})
    except json.JSONDecodeError as exc:
        return [Finding("FAIL", "binding-descriptions", f"package.json is not valid JSON: {exc}")]
    findings = []
    for name in sorted(required | referenced):
        description = (bindings.get(name) or {}).get("description", "")
        if not description and name in required:
            findings.append(Finding("FAIL", "binding-descriptions",
                                    f"{name} has no package.json cloudflare.bindings description; deployers won't know to change it"))
        elif not description:
            findings.append(Finding("WARN", "binding-descriptions",
                                    f"code reads env.{name} but it is not described; fine if generated by the deploy script or dev-only"))
        elif re.search(r"ENCRYPTION|SIGNING|SECRET|PRIVATE", name) and "openssl" not in description.lower():
            findings.append(Finding("WARN", "binding-descriptions",
                                    f"{name}'s description should say how to generate it (e.g. `openssl rand -hex 32`)"))
    if not findings:
        findings.append(Finding("PASS", "binding-descriptions", f"{len(required)} deployer-entered secret(s) described"))
    elif not [f for f in findings if f.level == "FAIL"]:
        findings.append(Finding("PASS", "binding-descriptions", f"all {len(required)} deployer-entered secret(s) described"))
    return findings


def secret_names_in_use(repo: Path) -> tuple[set[str], set[str]]:
    """(required, referenced): uncommented secret-like keys in .dev.vars.example are what the
    deployer must enter; secret-like env.X reads in source are only referenced."""
    required = set()
    for line in read(repo, repo / ".dev.vars.example").splitlines():
        match = re.match(r"^\s*([A-Z][A-Z0-9_]+)\s*=", line)
        if match and SECRET_NAME.search(match.group(1)):
            required.add(match.group(1))
    referenced = set()
    for path in source_files(repo):
        if TEST_FILE.search(path.relative_to(repo).as_posix()):
            continue
        referenced.update(n for n in ENV_REFERENCE.findall(read(repo, path)) if SECRET_NAME.search(n))
    if not is_repo_file(repo, repo / ".dev.vars.example"):
        required = set(referenced)  # no example file: every secret read by code must be explained
    return required, referenced - required


def check_gitignore(repo: Path) -> list[Finding]:
    ignore = read(repo, repo / ".gitignore")
    findings = []
    if not re.search(r"(?m)^\.dev\.vars\s*$", ignore):
        findings.append(Finding("FAIL", "gitignore", ".gitignore must list .dev.vars (local secrets)"))
    if not re.search(r"(?m)^\.env\b", ignore):
        findings.append(Finding("WARN", "gitignore", ".gitignore should list .env and .env.*"))
    tracked = tracked_files(repo)
    if tracked is not None:
        leaked = sorted(f for f in tracked if re.search(r"(^|/)\.dev\.vars$|(^|/)\.env$|wrangler\.private\.toml$", f))
        if leaked:
            findings.append(Finding("FAIL", "gitignore", f"secret files are committed: {', '.join(leaked)}; remove and rotate"))
    example = repo / ".dev.vars.example"
    if not is_repo_file(repo, example):
        findings.append(Finding("WARN", "dev-vars-example", "add .dev.vars.example with placeholder values for contributors"))
    for line in read(repo, example).splitlines():
        name = line.split("=", 1)[0].strip()
        if name in BYPASS_FLAGS:
            findings.append(Finding("WARN", "dev-vars-example",
                                    f".dev.vars.example sets {name}; the deploy form reads this file, so deployers are offered it. "
                                    "Document it as a .dev.vars-only line instead"))
    if not findings:
        findings.append(Finding("PASS", "gitignore", "local secret files are ignored and none are tracked"))
    return findings


def check_source(repo: Path) -> list[Finding]:
    files = [p for p in source_files(repo) if not TEST_FILE.search(p.relative_to(repo).as_posix())]
    corpus = {path: read(repo, path) for path in files}
    findings = []
    verifiers = {p for p, text in corpus.items() if "cdn-cgi/access/certs" in text and "crypto.subtle.verify" in text}
    gate_definitions = {p for p, text in corpus.items() if re.search(r"export\s+(async\s+)?function\s+accessGate\b", text)}
    wired = any(GATE_CALL.search(text) for p, text in corpus.items() if p not in verifiers | gate_definitions)
    verifies_jwt = bool(verifiers) and wired
    if not verifiers:
        findings.append(Finding("FAIL", "access-jwt",
                                "no Cloudflare Access JWT verification found (JWKS fetch + signature verify); "
                                "Access alone can be bypassed if the Worker URL is ever left Public"))
    elif not wired:
        findings.append(Finding("FAIL", "access-jwt",
                                "the Access JWT verifier exists but no request handler calls it (accessGate/verifyAccessRequest)"))
    for path, text in corpus.items():
        relative = path.relative_to(repo).as_posix()
        if TEST_FILE.search(relative):
            continue
        for match in HARDCODED_SECRET.finditer(text):
            # Heuristic: public client ids look the same as secrets. Confirm by hand; gitleaks in CI is the real gate.
            findings.append(Finding("WARN", "hardcoded-secret",
                                    f"{relative}: literal assigned to '{' '.join(match.group(0).split())[:40]}...'; confirm it is a public identifier"))
    if not any("AES-GCM" in text for text in corpus.values()) and any(
        re.search(r"password|credential|token", text, re.I) for text in corpus.values()
    ):
        findings.append(Finding("WARN", "encryption-at-rest",
                                "source handles credentials but has no AES-GCM encryption; stored secrets may be plaintext"))
    if verifies_jwt:
        findings.append(Finding("PASS", "access-jwt", "Worker verifies the Access JWT and a handler calls it"))
    return findings


def chosen_updates(repo: Path) -> str | None:
    """The updates adapter recorded by the generator; manual and none need no workflow."""
    lock = repo / ".scaffolds" / "cloudflare-self-hosting.json"
    try:
        return json.loads(read(repo, lock)).get("adapters", {}).get("updates")
    except ValueError:
        return None


def check_readme_and_updates(repo: Path) -> list[Finding]:
    readme = next((p for p in repo.glob("README*") if is_repo_file(repo, p)), None)
    findings = []
    if readme is None or DEPLOY_BUTTON not in read(repo, readme):
        findings.append(Finding("FAIL", "deploy-button", f"README has no Deploy to Cloudflare button ({DEPLOY_BUTTON})"))
    elif "openssl rand" not in read(repo, readme):
        findings.append(Finding("WARN", "deploy-button", "README should tell deployers to generate keys with `openssl rand -hex 32`"))
    else:
        findings.append(Finding("PASS", "deploy-button", "README has the button and key-generation instructions"))
    sync = repo / "scripts" / "sync-upstream.mjs"
    if "github.com/OWNER/REPO.git" in read(repo, sync):
        findings.append(Finding("WARN", "upstream-updates",
                                "the upstream repository is still OWNER/REPO; re-run the generator with --set upstream_repo=OWNER/NAME"))
    if not any(repo.glob("deploy/github/*.yml")) and chosen_updates(repo) in (None, "github-actions"):
        findings.append(Finding("WARN", "upstream-updates",
                                "no deploy/github/*.yml; deployed copies cannot pull updates (the button drops .github/workflows)"))
    wrangler_text = "".join(read(repo, repo / n) for n in WRANGLER_FILES)
    uses_queues = "queues" in wrangler_text
    package_text = read(repo, repo / "package.json")
    if uses_queues and "prebuild" not in package_text:
        findings.append(Finding("WARN", "queues-provisioned",
                                "Queues are bound but no prebuild step creates missing ones; the button provisions them at first "
                                "deploy only, so copies that update to a version adding a Queue break"))
    return findings


def audit(repo: Path) -> list[Finding]:
    return [
        *check_wrangler(repo),
        *check_bindings_described(repo, secret_names_in_use(repo)),
        *check_gitignore(repo),
        *check_source(repo),
        *check_readme_and_updates(repo),
    ]


def main(argv: list[str]) -> int:
    args = [a for a in argv if not a.startswith("--")]
    if len(args) != 1:
        print(__doc__.strip())
        return 2
    repo = Path(args[0]).resolve()
    if not repo.is_dir():
        print(f"error: {repo} is not a directory", file=sys.stderr)
        return 2
    findings = audit(repo)
    order = {"FAIL": 0, "WARN": 1, "PASS": 2}
    findings.sort(key=lambda f: order[f.level])
    if "--json" in argv:
        print(json.dumps([asdict(f) for f in findings], indent=2))
    else:
        for finding in findings:
            print(f"{finding.level:4}  {finding.check:22}  {finding.detail}")
        fails = sum(f.level == "FAIL" for f in findings)
        warns = sum(f.level == "WARN" for f in findings)
        print(f"\n{fails} FAIL, {warns} WARN")
    return 1 if any(f.level == "FAIL" for f in findings) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
