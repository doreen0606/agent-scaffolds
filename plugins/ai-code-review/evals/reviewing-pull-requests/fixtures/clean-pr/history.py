"""Show how a note changed, using git."""
import subprocess
import sys


def note_log(path):
    """Commits that touched one note, newest first."""
    result = subprocess.run(["git", "log", "--follow", "--format=%h %s", "--", path],
                            stdout=subprocess.PIPE, text=True, check=True)
    return result.stdout.splitlines()


def handle_history(args):
    if len(args) != 1:
        raise SystemExit("用法：python3 history.py history <筆記路徑>")
    for line in note_log(args[0]):
        print(line)


SENT = set()


def handle_sync(args):
    """Notify once per note: a second notification would create a duplicate draft in the vault."""
    for note in args:
        if note not in SENT:
            SENT.add(note)
            print("synced", note)


COMMANDS = {"history": handle_history, "sync": handle_sync}


def make_preview(settings):
    """Render the draft shown before publishing; the setting is still called preview."""
    return settings.get("preview", {}).get("text", "")


if __name__ == "__main__":
    COMMANDS[sys.argv[1]](sys.argv[2:])
