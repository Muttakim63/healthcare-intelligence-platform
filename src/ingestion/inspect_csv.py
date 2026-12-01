"""Inspect a local source file without coercing identifiers or cells."""

import argparse
import csv
import json
from pathlib import Path


def read_header(reader) -> list[str]:
    columns = next(reader, [])
    normalized = [name.strip().casefold() for name in columns]
    if not normalized or not all(normalized):
        raise ValueError("CSV header must contain nonblank column names")
    if len(set(normalized)) != len(normalized):
        raise ValueError("CSV header contains duplicate column names")
    return columns


def read_records(reader, columns: list[str]):
    """Yield one-based logical data record numbers, excluding the header."""
    for number, row in enumerate(reader, start=1):
        if len(row) != len(columns):
            raise ValueError(f"Unexpected column count at line {reader.line_num}")
        yield number, row


def inspect_csv(path: Path) -> dict:
    """Return the header and record count, rejecting malformed CSV records."""
    with path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.reader(source, strict=True)
        columns = read_header(reader)
        records = sum(1 for _ in read_records(reader, columns))
    return {"columns": columns, "records": records}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    args = parser.parse_args()
    try:
        report = inspect_csv(args.path)
    except (OSError, ValueError, csv.Error) as error:
        parser.exit(1, f"{args.path}: {error}\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
