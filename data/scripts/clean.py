"""Signova Data Quality Audit & Cleaning CLI.

Evaluates images and videos from an inventory CSV against quality thresholds:
- Corrupted/unreadable files
- Motion blur (Laplacian variance < threshold)
- Extreme dark or overexposed lighting (HSV-V bounds)
- Exact MD5 duplicate removal
- Truncated/short video clips (frame_count < min_frames)

Outputs a clean audit log marking each item as 'keep' or 'quarantine' with reason.
"""

import argparse
import csv
import json
from pathlib import Path
import cv2
import numpy as np


def measure_image_quality(img_path: Path) -> tuple[bool, float, float]:
    """Decode an image and measure sharpness and exposure for the quality audit.

    :param img_path: Path to the input image, including Unicode filenames.
    :returns: Readability flag, grayscale Laplacian variance, and mean HSV value. Both measurements
        are zero if decoding fails.
    """
    try:
        buf = np.fromfile(str(img_path), dtype=np.uint8)
        img = cv2.imdecode(buf, cv2.IMREAD_COLOR)
        if img is None:
            return False, 0.0, 0.0
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        blur_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
        hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
        brightness = float(hsv[:, :, 2].mean())
        return True, round(blur_var, 2), round(brightness, 2)
    except Exception:
        return False, 0.0, 0.0


def run_cleaning(
    source_dir: Path,
    inventory_csv: Path,
    config_json: Path,
    output_csv: Path,
) -> None:
    """Audit media against configured quality thresholds and report decisions for unreadable,
    duplicate, or low-quality samples.

    :param source_dir: Directory from which inventory relative paths are resolved.
    :param inventory_csv: CSV containing inventory rows and media metadata.
    :param config_json: JSON configuration containing the quality_audit thresholds.
    :param output_csv: Destination CSV for audit decisions and measurements on nonempty input.
    """
    with open(config_json, "r", encoding="utf-8") as f:
        cfg = json.load(f)["quality_audit"]

    blur_min = float(cfg.get("blur_laplacian_min", 40.0))
    v_min = float(cfg.get("brightness_hsv_v_min", 25.0))
    v_max = float(cfg.get("brightness_hsv_v_max", 240.0))
    min_frames = int(cfg.get("min_video_frames", 15))

    seen_md5: set[str] = set()
    audited_rows = []
    stats = {"keep": 0, "quarantine": 0}

    with open(inventory_csv, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            rel_path = row["relative_path"]
            fpath = source_dir / rel_path
            md5 = row["md5"]
            media_type = row["media_type"]

            status = "keep"
            reason = "ok"
            blur_score = 0.0
            brightness = 0.0

            if row["readable"].lower() != "true" or int(row["size_bytes"]) == 0:
                status, reason = "quarantine", "corrupted_or_unreadable"
            elif md5 in seen_md5:
                status, reason = "quarantine", "exact_md5_duplicate"
            elif media_type == "image":
                ok, blur_score, brightness = measure_image_quality(fpath)
                if not ok:
                    status, reason = "quarantine", "corrupted_decode"
                elif blur_score < blur_min:
                    status, reason = "quarantine", f"blurry_laplacian_{blur_score}"
                elif brightness < v_min:
                    status, reason = "quarantine", f"too_dark_hsv_{brightness}"
                elif brightness > v_max:
                    status, reason = "quarantine", f"overexposed_hsv_{brightness}"
            elif media_type == "video":
                frames = int(row.get("frame_count", 0))
                if frames < min_frames:
                    status, reason = "quarantine", f"short_video_{frames}_frames"

            if status == "keep" and md5:
                seen_md5.add(md5)

            stats[status] += 1
            audited_rows.append({
                **row,
                "blur_laplacian": blur_score,
                "hsv_brightness": brightness,
                "audit_status": status,
                "audit_reason": reason,
            })

    output_csv.parent.mkdir(parents=True, exist_ok=True)
    if audited_rows:
        with open(output_csv, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(audited_rows[0].keys()))
            writer.writeheader()
            writer.writerows(audited_rows)

    print(f"[clean] Audited {len(audited_rows)} items -> Keep: {stats['keep']}, Quarantined: {stats['quarantine']}")


def main() -> None:
    """Read source, inventory, configuration, and output paths from the CLI and write the media audit."""
    parser = argparse.ArgumentParser(description="Signova Quality Audit & Cleaning CLI")
    parser.add_argument("--source", type=Path, required=True, help="Root directory of raw dataset")
    parser.add_argument("--inventory", type=Path, required=True, help="Input inventory CSV")
    parser.add_argument("--config", type=Path, required=True, help="Pipeline config JSON")
    parser.add_argument("--output", type=Path, required=True, help="Output cleaning audit CSV")
    args = parser.parse_args()
    run_cleaning(args.source, args.inventory, args.config, args.output)


if __name__ == "__main__":
    main()
