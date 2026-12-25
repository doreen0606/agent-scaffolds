#!/usr/bin/env python3
"""Import posts, then summarize each topic with a model CLI, several at a time."""
import argparse
import json
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

STATE = Path("state.json")


def ask_model(role, topic):
    print(f"calling model for {role} {topic}")
    reply = subprocess.run(["modelcli", role], input=topic, capture_output=True, text=True, check=True).stdout
    return json.loads(reply)["items"][0]


def summarize(topic):
    note = ask_model("write", topic)
    grade = ask_model("grade", json.dumps(note))
    return {"topic": topic, "note": note, "score": grade["score"]}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("file")
    parser.add_argument("--failed", action="store_true", help="retry failed")
    args = parser.parse_args()
    topics = sorted(set(Path(args.file).read_text().splitlines()))
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(summarize, topics))
    STATE.write_text(json.dumps(results))
    print("drafts written", [r["score"] for r in results])


if __name__ == "__main__":
    main()
