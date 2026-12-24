"""Agent runners for behavior evals: one adapter per AI runtime, chosen with --agent.

Each runner installs the skill where its runtime looks for skills, runs one non-interactive
task in the work dir, and returns the final reply. Adding a runtime means adding a class here
and an entry in RUNNERS; run_behavior_evals.py does not change.

Only Claude is implemented. A Codex runner would install into .agents/skills and call
`codex exec`; it is listed in docs/eval-guide.md as not yet available because it has not been run.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from model_client import ModelError

AGENT_TIMEOUT_SECONDS = 900  # multi-file edits on a fixture repo finish well inside 15 min


class ClaudeRunner:
    """`claude -p` with file tools and a short Bash allowlist; never bypasses permissions."""

    binary = "claude"
    skills_dir = Path(".claude") / "skills"
    # Shell commands that cannot run arbitrary code. python3 is allowed only for the skill's own
    # scripts. This is a permission boundary, not a sandbox (docs/eval-guide.md).
    # Use the `prefix *` form: a `prefix:*` rule whose prefix ends in "/" matches nothing.
    allowed_tools = (
        "Read Write Edit Glob Grep "
        "Bash(ls *) Bash(mkdir *) Bash(openssl rand *) Bash(git diff *) Bash(git log *) "
        "Bash(python3 .claude/skills/*)"
    )

    def tools_for(self, workdir: Path) -> str:
        """The allowlist plus the skill scripts by absolute path, which is how agents usually call them."""
        roots = {str(workdir), str(workdir.resolve())}
        return " ".join([self.allowed_tools, *(f"Bash(python3 {root}/.claude/skills/*)" for root in sorted(roots))])

    def run(self, workdir: Path, query: str, *, with_skill: bool, model: str, bare: bool) -> str:
        command = [
            self.binary, "-p", query, "--output-format", "json", "--model", model,
            "--permission-mode", "acceptEdits", "--allowedTools", self.tools_for(workdir),
            "--setting-sources", "project",
            "--strict-mcp-config",  # no MCP servers: they reach outside the work dir
        ]
        if not with_skill:
            command.append("--disable-slash-commands")
        if bare:
            command.append("--bare")
        result = subprocess.run(command, cwd=workdir, capture_output=True, text=True,
                                timeout=AGENT_TIMEOUT_SECONDS)
        if result.returncode != 0:
            raise ModelError(f"agent run failed (exit {result.returncode}): {result.stderr.strip()[:500]}")
        try:
            return json.loads(result.stdout).get("result", "")
        except json.JSONDecodeError:
            return result.stdout


RUNNERS = {"claude": ClaudeRunner}


def get_runner(name: str):
    if name not in RUNNERS:
        raise ModelError(f"unknown agent '{name}'; available: {', '.join(RUNNERS)}")
    runner = RUNNERS[name]()
    if shutil.which(runner.binary) is None:
        raise ModelError(f"the '{runner.binary}' CLI is required to run this agent")
    return runner
