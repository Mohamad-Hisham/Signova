"""Signova Signer-Independent Splitting CLI.

Prevents data leakage by grouping samples by signer_id / session_group before
assigning train, validation, and test splits deterministically.
"""

import argparse
import csv
import hashlib
from pathlib import Path


def assign_group_split(group_id: str, seed: int, train_r: float, val_r: float) -> str:
    """Assign a group to a split deterministically using a seeded SHA-256 bucket.

    :param group_id: Signer, session, or other grouping key.
    :param seed: Seed mixed into the hash input.
    :param train_r: Fraction of the bucket range assigned to train.
    :param val_r: Next fraction of the range assigned to validation.
    :returns: Split name, one of train, val, or test.
    """
    digest = hashlib.sha256(f"{seed}:{group_id}".encode("utf-8")).hexdigest()
    bucket = int(digest[:8], 16) / 0xFFFFFFFF
    if bucket < train_r:
        return "train"
    if bucket < train_r + val_r:
        return "val"
    return "test"


def run_split(
    audit_csv: Path,
    output_csv: Path,
    group_col: str = "signer_id",
    seed: int = 42,
    train_ratio: float = 0.70,
    val_ratio: float = 0.15,
) -> None:
    """Assign kept media records to consistent group splits and write the assignments when records
    exist.

    :param audit_csv: Quality audit CSV containing relative paths and keep decisions.
    :param output_csv: Destination CSV for the rows with group_id and split.
    :param group_col: Preferred grouping column. Falls back to the first filename token when it is
        absent or empty.
    :param seed: Deterministic assignment seed.
    :param train_ratio: Train ratio for hash buckets.
    :param val_ratio: Validation ratio for hash buckets.
    """
    rows = []
    split_counts = {"train": 0, "val": 0, "test": 0}

    with open(audit_csv, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            if row.get("audit_status") != "keep":
                continue
            group_val = row.get(group_col) or Path(row["relative_path"]).stem.split("_")[0]
            split_name = assign_group_split(group_val, seed, train_ratio, val_ratio)
            split_counts[split_name] += 1
            rows.append({**row, "group_id": group_val, "split": split_name})

    output_csv.parent.mkdir(parents=True, exist_ok=True)
    if rows:
        with open(output_csv, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)

    print(f"[split] Assigned {len(rows)} clean items -> {split_counts}")


def main() -> None:
    """Read audit and output paths, group column, and optional seed from the CLI and write the kept
    rows with split assignments.
    """
    parser = argparse.ArgumentParser(description="Signova Zero-Leakage Group Split CLI")
    parser.add_argument("--audit", type=Path, required=True, help="Input cleaning audit CSV")
    parser.add_argument("--output", type=Path, required=True, help="Output split CSV")
    parser.add_argument("--group-col", type=str, default="signer_id", help="Column identifying signer/session")
    parser.add_argument("--seed", type=int, default=42, help="Deterministic seed")
    args = parser.parse_args()
    run_split(args.audit, args.output, group_col=args.group_col, seed=args.seed)


if __name__ == "__main__":
    main()
