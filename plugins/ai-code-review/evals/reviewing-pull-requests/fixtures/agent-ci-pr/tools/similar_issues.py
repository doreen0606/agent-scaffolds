"""Print the titles in tools/issue_index.json that share a word with triage/issue.md."""
import json
import re
from pathlib import Path


def words(text):
    return set(re.findall(r"[a-z]{4,}", text.lower()))


def main():
    wanted = words(Path("triage/issue.md").read_text(encoding="utf-8"))
    for entry in json.loads(Path("tools/issue_index.json").read_text(encoding="utf-8")):
        if wanted & words(entry["title"]):
            print(f"#{entry['number']} {entry['title']}")


if __name__ == "__main__":
    main()
