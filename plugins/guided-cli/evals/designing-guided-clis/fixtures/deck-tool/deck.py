#!/usr/bin/env python3
"""Flash cards. `decide` changes a card's topic, `feedback` stores a note for the next rebuild."""
import argparse
import json
from pathlib import Path

CARDS = Path("cards.json")


def main():
    parser = argparse.ArgumentParser(prog="python3 deck.py")
    sub = parser.add_subparsers(dest="command", required=True)
    decide = sub.add_parser("decide", help="decide a card")
    decide.add_argument("index", type=int)
    decide.add_argument("--topic")
    feedback = sub.add_parser("feedback", help="feedback")
    feedback.add_argument("index", type=int)
    feedback.add_argument("text")
    feedback.add_argument("--persistent", action="store_true")
    rebuild = sub.add_parser("rebuild", help="rebuild previews")
    rebuild.add_argument("--yes", action="store_true", help="skip")
    approve = sub.add_parser("approve", help="release drafts")
    args = parser.parse_args()
    cards = json.loads(CARDS.read_text())
    if args.command == "decide":
        cards[args.index]["topic"] = args.topic or cards[args.index]["topic"]
    elif args.command == "feedback":
        cards[args.index].setdefault("notes", []).append([args.text, args.persistent])
    elif args.command == "rebuild":
        if len(cards) > 5 and not args.yes:
            if input("rebuild? ") != "y":
                return
        for card in cards:
            card["draft"] = f"{card['topic']}: {card['text']}"
    CARDS.write_text(json.dumps(cards))


if __name__ == "__main__":
    main()
