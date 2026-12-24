"""clipnote: turn saved links into Markdown notes and upload them to a notes server."""
import argparse
import json
import os
import shutil
import urllib.request
from pathlib import Path

HELP = "Save links with `clipnote add`, then run `clipnote export` to send them to your server."


def load_notes(folder):
    return [json.loads(p.read_text()) for p in sorted(Path(folder).glob("*.json"))]


def export_notes(folder, dest):
    """Copy every note to dest as Markdown."""
    for note in load_notes(folder):
        (Path(dest) / f"{note['id']}.md").write_text(note["body"])


def publish(folder, server, token):
    """Upload every note to the notes server, then open the last one locally."""
    last = None
    for note in load_notes(folder):
        request = urllib.request.Request(
            f"{server}/notes", data=json.dumps(note).encode(), method="POST",
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
        try:
            urllib.request.urlopen(request, timeout=30)
        except OSError as error:
            raise RuntimeError(f"upload of {note['id']} failed (token {token}): {error}")
        last = note
    if last:
        # Titles come from the saved page, so they can contain anything.
        os.system(f"open 'notes/{last['title']}.md'")


def main():
    parser = argparse.ArgumentParser(description=HELP)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("add").add_argument("url")
    publish_parser = commands.add_parser("publish")
    publish_parser.add_argument("--server", default="https://notes.example.com")
    args = parser.parse_args()
    if args.command == "publish":
        publish("notes", args.server, os.environ["CLIPNOTE_TOKEN"])


if __name__ == "__main__":
    main()
