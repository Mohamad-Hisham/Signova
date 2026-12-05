"""Signova Release Validation CLI.

Verifies zero data leakage across train/val/test manifests:
- Zero overlapping group_id (signer/session) between train and test/val
- Zero overlapping MD5 checksums across splits
- Valid relative paths (no local absolute paths leaked)
"""

import argparse
import csv
from pathlib import Path


def read_manifest(path: Path) -> list[dict]:
    """Load rows from one CSV manifest if it exists.

    :param path: Manifest file path.
    :returns: List of row dictionaries, or an empty list for a missing file.
    """
    if not path.exists():
        return []
    with open(path, "r", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def validate_manifests(manifests_dir: Path) -> bool:
    """Require training rows, detect specified train/validation and train/test overlaps, and reject
    absolute paths.

    :param manifests_dir: Directory containing the train, validation, and test manifest CSVs.
    :returns: True if the checks pass, otherwise False. Prints the results to standard output.
    """
    train = read_manifest(manifests_dir / "train_manifest.csv")
    val = read_manifest(manifests_dir / "val_manifest.csv")
    test = read_manifest(manifests_dir / "test_manifest.csv")

    if not train:
        print("[validate] FAIL: train_manifest.csv is missing or empty.")
        return False

    def collect_sets(rows: list[dict]) -> tuple[set[str], set[str]]:
        """Extract distinct nonempty grouping IDs and checksums from one split.

        :param rows: Rows loaded from a manifest CSV.
        :returns: Pair of sets containing group IDs and MD5 checksums.
        """
        groups = {r["group_id"] for r in rows if r.get("group_id")}
        hashes = {r["md5"] for r in rows if r.get("md5")}
        return groups, hashes

    tr_g, tr_h = collect_sets(train)
    va_g, va_h = collect_sets(val)
    te_g, te_h = collect_sets(test)

    errors = []
    if tr_g & te_g:
        errors.append(f"Signer/Group leakage between train & test: {len(tr_g & te_g)} groups")
    if tr_g & va_g:
        errors.append(f"Signer/Group leakage between train & val: {len(tr_g & va_g)} groups")
    if tr_h & te_h:
        errors.append(f"Duplicate MD5 leakage between train & test: {len(tr_h & te_h)} files")

    for name, rows in [("train", train), ("val", val), ("test", test)]:
        for r in rows:
            p = r.get("relative_path", "")
            if p.startswith("/") or (len(p) > 1 and p[1] == ":"):
                errors.append(f"Absolute path leaked in {name}: {p}")
                break

    if errors:
        for e in errors:
            print(f"[validate] FAIL: {e}")
        return False

    print(f"[validate] PASS: Zero leakage verified (Train={len(train)}, Val={len(val)}, Test={len(test)})")
    return True


def main() -> None:
    """Read the manifest directory from the CLI and validate the release. Exit with status zero on
    success or one when validation fails.
    """
    parser = argparse.ArgumentParser(description="Signova Release Validation CLI")
    parser.add_argument("--manifests-dir", type=Path, required=True, help="Directory with split manifests")
    args = parser.parse_args()
    ok = validate_manifests(args.manifests_dir)
    raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    main()
