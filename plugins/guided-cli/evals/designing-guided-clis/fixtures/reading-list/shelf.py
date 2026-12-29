#!/usr/bin/env python3
"""Reading list: collect saved links, sort them with a model, review and publish notes."""
import argparse
import json
import subprocess
from pathlib import Path

HOME = Path.home() / ".shelf"
DB = HOME / "items.json"
BLUE, OFF = "\033[34m", "\033[0m"


def load():
    return json.loads(DB.read_text())


def save(items):
    HOME.mkdir(exist_ok=True)
    DB.write_text(json.dumps(items, ensure_ascii=False))


def setup():
    folder = input(BLUE + "folder: " + OFF)
    language = input("language: ")
    HOME.mkdir(exist_ok=True)
    (HOME / "config.json").write_text(json.dumps({"folder": folder, "language": language}))
    print("ok")


def sync(path):
    items = load() if DB.exists() else []
    for line in Path(path).read_text().splitlines():
        url, title = line.split(",", 1)
        items.append({"url": url, "title": title, "tag": None, "confirmed": False})
    print(f"found {len(items)}")
    for item in items:
        if not item["tag"]:
            reply = subprocess.run(["tagger", item["title"]], capture_output=True, text=True, check=True)
            item["tag"] = reply.stdout.strip()
    save(items)
    print("done")


def review():
    for number, item in enumerate(load()):
        print(number, item)
        answer = input("action: ")
        if answer == "e":
            item["tag"] = input("tag: ")


def publish():
    items = load()
    if not all(item["confirmed"] for item in items):
        raise ValueError("unconfirmed items")
    folder = json.loads((HOME / "config.json").read_text())["folder"]
    Path(folder, "links.md").write_text("\n".join(f"- [{i['title']}]({i['url']})" for i in items))


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("setup")
    sub.add_parser("sync").add_argument("path")
    sub.add_parser("review")
    sub.add_parser("publish")
    args = parser.parse_args()
    {"setup": setup, "review": review, "publish": publish}.get(args.cmd, lambda: sync(args.path))()


if __name__ == "__main__":
    main()
