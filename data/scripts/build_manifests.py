"""Signova Manifest Builder CLI.

Harmonizes raw folder labels into standardized Unicode semantic IDs and builds
separate train, val, and test manifests using safe relative paths.
"""

import argparse
import csv
import json
from pathlib import Path


def load_alias_map(labels_json: Path) -> dict[str, dict]:
    """Index canonical alphabet records by normalized alias, semantic ID, and Arabic character.

    :param labels_json: Path to the canonical label JSON.
    :returns: Dictionary mapping stripped lowercase labels to class records.
    """
    with open(labels_json, "r", encoding="utf-8") as f:
        data = json.load(f)
    alias_map = {}
    for item in data["classes"]:
        for alias in item.get("aliases", []) + [item["semantic_id"], item["arabic_char"]]:
            alias_map[alias.strip().lower()] = item
    return alias_map


def run_build_manifests(split_csv: Path, labels_json: Path, out_dir: Path) -> None:
    """Resolve raw labels to canonical classes, group rows by split, and write manifest CSVs for
    nonempty splits.

    :param split_csv: Input CSV containing paths, raw labels, groups, split names, and hashes.
    :param labels_json: Canonical label JSON including aliases and indices.
    :param out_dir: Directory in which to save the train, validation, and test manifests.
    """
    alias_map = load_alias_map(labels_json)
    buckets: dict[str, list[dict]] = {"train": [], "val": [], "test": []}
    unmapped = 0

    with open(split_csv, "r", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            raw_lbl = row["raw_label"].strip().lower()
            cls_info = alias_map.get(raw_lbl)
            if not cls_info:
                unmapped += 1
                continue
            split_name = row["split"]
            if split_name not in buckets:
                continue
            buckets[split_name].append({
                "relative_path": row["relative_path"],
                "semantic_id": cls_info["semantic_id"],
                "class_index": cls_info["index"],
                "arabic_char": cls_info["arabic_char"],
                "group_id": row["group_id"],
                "md5": row["md5"],
            })

    out_dir.mkdir(parents=True, exist_ok=True)
    for split_name, rows in buckets.items():
        out_path = out_dir / f"{split_name}_manifest.csv"
        if rows:
            with open(out_path, "w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
                writer.writeheader()
                writer.writerows(rows)
        print(f"[build_manifests] {split_name}: {len(rows)} rows -> {out_path}")

    if unmapped:
        print(f"[build_manifests] Warning: {unmapped} rows skipped due to unmapped labels.")


def main() -> None:
    """Read split CSV, labels JSON, and output directory from the CLI, then build canonical split
    manifests.
    """
    parser = argparse.ArgumentParser(description="Signova Manifest Builder CLI")
    parser.add_argument("--split-csv", type=Path, required=True, help="Input split CSV")
    parser.add_argument("--labels", type=Path, required=True, help="Canonical labels JSON")
    parser.add_argument("--out-dir", type=Path, required=True, help="Output directory for manifests")
    args = parser.parse_args()
    run_build_manifests(args.split_csv, args.labels, args.out_dir)


if __name__ == "__main__":
    main()
