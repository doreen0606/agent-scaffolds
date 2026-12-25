"""The audit script, run on the fixture before and after the scaffold and the skill's edits."""
from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / "skills" / "setting-up-cloudflare-self-hosting"
ASSETS = SKILL / "assets"
CORE = ROOT / "core" / "templates"
FIXTURE = ROOT / "evals" / "setting-up-cloudflare-self-hosting" / "fixtures" / "plain-worker"

spec = importlib.util.spec_from_file_location("audit", SKILL / "scripts" / "audit_deploy_readiness.py")
audit = importlib.util.module_from_spec(spec)
sys.modules["audit"] = audit  # dataclasses resolve types through sys.modules
spec.loader.exec_module(audit)


def failing_checks(repo: Path) -> set[str]:
    return {f.check for f in audit.audit(repo) if f.level == "FAIL"}


def apply_templates(repo: Path) -> None:
    """Do what the skill's workflow does to the fixture: run the generator, then the manual edits."""
    subprocess.run([sys.executable, str(SKILL / "scripts" / "scaffold.py"), "apply", "--target", str(repo),
                    "--use", "updates=github-actions", "--use", "provisioning=deploy-script",
                    "--set", "app_name=habit-tracker", "--set", "upstream_repo=octo/habit-tracker"],
                   check=True, capture_output=True)
    (repo / "wrangler.toml").write_text(
        (ASSETS / "wrangler.toml").read_text().replace("__APP_NAME__", "habit-tracker").replace("__TODAY__", "2026-12-22")
    )
    package = json.loads((repo / "package.json").read_text())
    snippet = json.loads((ASSETS / "package.cloudflare.json").read_text())
    package["scripts"].update(snippet["scripts"])
    package["cloudflare"] = snippet["cloudflare"]
    (repo / "package.json").write_text(json.dumps(package, indent=2))
    with open(repo / ".gitignore", "a") as handle:
        handle.write((ASSETS / "gitignore.snippet").read_text())
    index = repo / "src" / "index.ts"
    index.write_text(
        'import { accessGate } from "./access-gate";\n'
        + index.read_text().replace(
            "    const url = new URL(request.url);",
            "    const denied = await accessGate(request, env);\n    if (denied) return denied;\n    const url = new URL(request.url);",
        )
    )
    readme = repo / "README.md"
    readme.write_text(readme.read_text() + "\n" + (ASSETS / "README-deploy-section.md").read_text())


class AuditTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="audit-test-"))
        self.repo = self.tmp / "repo"
        shutil.copytree(FIXTURE, self.repo)

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_insecure_fixture_fails_the_expected_checks(self) -> None:
        self.assertEqual(
            failing_checks(self.repo),
            {"no-resource-ids", "secrets-not-vars", "gitignore", "access-jwt", "deploy-button"},
        )

    def test_fixture_with_templates_applied_has_no_failures(self) -> None:
        apply_templates(self.repo)
        findings = audit.audit(self.repo)
        self.assertEqual([f for f in findings if f.level == "FAIL"], [])
        self.assertIn("access-jwt", {f.check for f in findings if f.level == "PASS"})

    def test_deployer_entered_secret_without_description_fails(self) -> None:
        apply_templates(self.repo)
        package = json.loads((self.repo / "package.json").read_text())
        del package["cloudflare"]["bindings"]["CONFIG_ENCRYPTION_KEY"]
        (self.repo / "package.json").write_text(json.dumps(package))
        self.assertIn("binding-descriptions", failing_checks(self.repo))

    def test_commented_and_generated_secrets_are_not_required(self) -> None:
        apply_templates(self.repo)
        with open(self.repo / ".dev.vars.example", "a") as handle:
            handle.write("# VAPID_PRIVATE_KEY=generated-by-deploy-script\n")
        (self.repo / "src" / "push.ts").write_text("export const k = (env: any) => env.VAPID_PRIVATE_KEY;\n")
        findings = audit.audit(self.repo)
        self.assertNotIn("binding-descriptions", {f.check for f in findings if f.level == "FAIL"})
        self.assertTrue(any(f.level == "WARN" and "VAPID_PRIVATE_KEY" in f.detail for f in findings))

    def test_committed_dev_vars_fails(self) -> None:
        apply_templates(self.repo)
        (self.repo / ".dev.vars").write_text("CONFIG_ENCRYPTION_KEY=x\n")
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        subprocess.run(["git", "-C", str(self.repo), "add", "-f", ".dev.vars"], check=True)
        details = [f.detail for f in audit.audit(self.repo) if f.check == "gitignore" and f.level == "FAIL"]
        self.assertTrue(any(".dev.vars" in d for d in details), details)

    def test_hardcoded_literal_is_a_warning_and_tests_are_ignored(self) -> None:
        apply_templates(self.repo)
        (self.repo / "src" / "client.ts").write_text('const API_TOKEN = "AbC123dEf456GhI789jKl012MnO345pQ";\n')
        (self.repo / "src" / "client.test.ts").write_text('const API_TOKEN = "ZzZ123dEf456GhI789jKl012MnO345pQ";\n')
        (self.repo / "src" / "paths.ts").write_text('const TOKEN_PATH = "/gateway/prod-oidc/connect/token/abc123";\n')
        warned = [f.detail for f in audit.audit(self.repo) if f.check == "hardcoded-secret"]
        self.assertEqual(len(warned), 1)
        self.assertIn("src/client.ts", warned[0])

    def test_links_cannot_read_outside_the_repository(self) -> None:
        outside = self.tmp / "outside"
        outside.mkdir()
        (outside / "client.ts").write_text('const API_TOKEN = "FAKE123fake456fake789fake012fake345f";\n')
        (outside / "wrangler.toml").write_text('account_id = "fake"\n[vars]\nOUTSIDE_TOKEN = "x"\n')
        (outside / "vars").write_text("OUTSIDE_SECRET=x\n")
        (outside / "package.json").write_text("{")
        (outside / "README.md").write_text("deploy.workers.cloudflare.com openssl rand\n")
        (self.repo / "src" / "linked.ts").symlink_to(outside / "client.ts")
        for name, points_to in (("wrangler.toml", "wrangler.toml"), (".dev.vars.example", "vars"),
                                ("package.json", "package.json"), ("README.md", "README.md")):
            (self.repo / name).unlink(missing_ok=True)
            (self.repo / name).symlink_to(outside / points_to)
        findings = audit.audit(self.repo)
        details = "\n".join(f.detail for f in findings)
        for leaked in ("FAKE123", "OUTSIDE_TOKEN", "OUTSIDE_SECRET", "not valid JSON"):
            self.assertNotIn(leaked, details)
        self.assertLessEqual({"wrangler-config", "binding-descriptions", "deploy-button"},
                             {f.check for f in findings if f.level == "FAIL"})

    def test_link_inside_the_repository_is_still_read(self) -> None:
        (self.repo / "wrangler.toml").rename(self.repo / "config.toml")
        (self.repo / "wrangler.toml").symlink_to("config.toml")
        self.assertIn("no-resource-ids", failing_checks(self.repo))

    def test_verifier_that_is_never_called_fails(self) -> None:
        apply_templates(self.repo)
        index = self.repo / "src" / "index.ts"
        index.write_text(index.read_text().replace("const denied = await accessGate(request, env);", "const denied = null;"))
        details = [f.detail for f in audit.audit(self.repo) if f.check == "access-jwt" and f.level == "FAIL"]
        self.assertTrue(any("no request handler calls it" in d for d in details), details)

    def test_verifier_only_in_tests_does_not_count(self) -> None:
        (self.repo / "tests").mkdir()
        shutil.copy(CORE / "src" / "access-auth.ts", self.repo / "tests" / "access-auth.ts")
        details = [f.detail for f in audit.audit(self.repo) if f.check == "access-jwt"]
        self.assertTrue(any("no Cloudflare Access JWT verification found" in d for d in details), details)

    def test_bypass_flags_are_flagged(self) -> None:
        apply_templates(self.repo)
        with open(self.repo / "wrangler.toml", "a") as handle:
            handle.write('\n[vars]\nLOCAL_DEV_MODE = "true"\n')
        with open(self.repo / ".dev.vars.example", "a") as handle:
            handle.write("DEMO_MODE=false\n")
        findings = audit.audit(self.repo)
        self.assertIn("no-bypass-flags", {f.check for f in findings if f.level == "FAIL"})
        self.assertTrue(any(f.level == "WARN" and "DEMO_MODE" in f.detail for f in findings))

    def test_cli_exit_codes(self) -> None:
        script = SKILL / "scripts" / "audit_deploy_readiness.py"
        failing = subprocess.run(["python3", "-I", str(script), str(self.repo)], capture_output=True, text=True)
        self.assertEqual(failing.returncode, 1)
        apply_templates(self.repo)
        passing = subprocess.run(["python3", "-I", str(script), str(self.repo), "--json"], capture_output=True, text=True)
        self.assertEqual(passing.returncode, 0, passing.stdout)
        self.assertIsInstance(json.loads(passing.stdout), list)
        usage = subprocess.run(["python3", "-I", str(script)], capture_output=True, text=True)
        self.assertEqual(usage.returncode, 2)


if __name__ == "__main__":
    unittest.main()
