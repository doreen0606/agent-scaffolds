#!/usr/bin/env python3
"""Reading list: add links, tag them and export the finished ones."""
import argparse
import json
from pathlib import Path

DB = Path.home() / ".shelf.json"


def load():
    return json.loads(DB.read_text())


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)
    add = sub.add_parser("add")
    add.add_argument("url")
    sub.add_parser("list")
    export = sub.add_parser("export")
    export.add_argument("--yes", action="store_true")
    args = parser.parse_args()
    if args.cmd == "add":
        items = load() if DB.exists() else []
        items.append({"url": args.url, "tag": input("tag: ")})
        DB.write_text(json.dumps(items))
    elif args.cmd == "list":
        for item in load():
            print(item)
    else:
        if not args.yes and input("continue? ") != "y":
            return
        Path("export.md").write_text("\n".join("- " + i["url"] for i in load()))


if __name__ == "__main__":
    main()
