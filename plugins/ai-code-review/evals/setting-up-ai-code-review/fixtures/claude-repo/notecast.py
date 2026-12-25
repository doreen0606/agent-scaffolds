"""Turn saved links into a weekly digest."""
import sys


def digest(links: list[str]) -> str:
    return "\n".join(f"- {link}" for link in links)


if __name__ == "__main__":
    print(digest(sys.argv[1:]))
