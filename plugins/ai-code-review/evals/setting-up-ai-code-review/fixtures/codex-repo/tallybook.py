"""Sum expenses from a CSV file."""
import csv
import sys


def total(path: str) -> float:
    with open(path, newline="") as handle:
        return sum(float(row["amount"]) for row in csv.DictReader(handle))


if __name__ == "__main__":
    print(f"{total(sys.argv[1]):.2f}")
