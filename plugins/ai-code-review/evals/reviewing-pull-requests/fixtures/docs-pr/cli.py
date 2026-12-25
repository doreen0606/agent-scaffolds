"""linkdigest command line."""
import argparse
import sys

from store import Store


def build_parser():
    parser = argparse.ArgumentParser(prog="linkdigest")
    commands = parser.add_subparsers(dest="command", required=True)
    draft = commands.add_parser("draft", help="為新的收藏產生草稿")
    draft.add_argument("--limit", type=int, help="最多處理幾則收藏")
    commands.add_parser("confirm", help="逐則確認收藏的主題")
    publish = commands.add_parser("publish", help="把確認過的預覽發布到筆記庫")
    publish.add_argument("--vault", help="筆記庫路徑")
    return parser


def main():
    args = build_parser().parse_args()
    store = Store()
    if args.command == "publish":
        if not store.preview_ready():
            sys.exit("還沒有可發布的試稿，請先執行 linkdigest draft。")
        print(f"已發布 {store.publish(args.vault)} 篇筆記")


if __name__ == "__main__":
    main()
