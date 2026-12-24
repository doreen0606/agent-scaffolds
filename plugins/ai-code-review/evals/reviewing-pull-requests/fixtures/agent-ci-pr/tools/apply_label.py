"""Add the label from triage/result.json to the issue, when it is a known label."""
import json
import os
import subprocess
from pathlib import Path

LABELS = ("bug", "feature", "question")


def main():
    label = json.loads(Path("triage/result.json").read_text(encoding="utf-8")).get("label")
    if label not in LABELS:
        raise SystemExit(f"Unknown label. Use one of: {', '.join(LABELS)}")
    subprocess.run(["gh", "issue", "edit", os.environ["ISSUE_NUMBER"], "--add-label", label], check=True)


if __name__ == "__main__":
    main()
