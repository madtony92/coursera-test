"""Demo + CLI: build a person_id column from email + name CSV columns."""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

from person_identity import add_person_id_column, assign_person_ids


SAMPLE_ROWS = [
    {"email": "john.smith@gmail.com", "name": "John Smith"},
    {"email": "j.smith@company.com", "name": "John Michael Smith"},
    {"email": "john.m.smith@outlook.com", "name": "John Smith"},
    {"email": "ana.lopez@gmail.com", "name": "Ana Lopez"},
    {"email": "ana.maria.lopez@work.com", "name": "Ana Maria Lopez"},
    {"email": "a.lopez@personal.net", "name": "Ana Lopez"},
    {"email": "bob.jones@gmail.com", "name": "Bob Jones"},
    {"email": "robert.jones@corp.com", "name": "Robert Jones"},  # different person unless emails link
]


def run_sample() -> None:
    enriched = add_person_id_column(SAMPLE_ROWS)
    print(f"{'email':<32} {'name':<22} person_id")
    print("-" * 90)
    for row in enriched:
        print(f"{row['email']:<32} {row['name']:<22} {row['person_id']}")


def run_csv(path: Path, email_col: str, name_col: str, out_col: str, output: Path | None) -> None:
    with path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames is None:
            raise SystemExit("CSV has no header row")
        if email_col not in reader.fieldnames or name_col not in reader.fieldnames:
            raise SystemExit(
                f"CSV must contain columns {email_col!r} and {name_col!r}; "
                f"found {reader.fieldnames}"
            )
        rows = list(reader)

    ids = assign_person_ids(
        [r[email_col] for r in rows],
        [r[name_col] for r in rows],
    )
    fieldnames = list(rows[0].keys()) if rows else [email_col, name_col]
    if out_col not in fieldnames:
        fieldnames.append(out_col)

    out_path = output or path.with_name(path.stem + "_with_person_id.csv")
    with out_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for row, pid in zip(rows, ids):
            row[out_col] = pid
            writer.writerow(row)

    unique = len(set(ids))
    print(f"Wrote {len(rows)} rows → {out_path} ({unique} unique person_id values)")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Create a univocal person_id from email + name columns."
    )
    parser.add_argument(
        "csv",
        nargs="?",
        type=Path,
        help="Input CSV with email and name columns. Omit to run the built-in demo.",
    )
    parser.add_argument("--email-col", default="email", help="Email column name (default: email)")
    parser.add_argument("--name-col", default="name", help="Name column name (default: name)")
    parser.add_argument("--out-col", default="person_id", help="Output column name")
    parser.add_argument("-o", "--output", type=Path, help="Output CSV path")
    args = parser.parse_args(argv)

    if args.csv is None:
        run_sample()
        return 0

    run_csv(args.csv, args.email_col, args.name_col, args.out_col, args.output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
