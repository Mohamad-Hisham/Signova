"""Signova Data Inventory CLI.

Scans raw image and video directories without modifying originals. Computes
SHA-256/MD5 checksums, media dimensions, color channel fidelity (True RGB vs
replicated grayscale), and video frame/FPS metadata.
"""

import argparse
import csv
import hashlib
import os
from pathlib import Path
import cv2
import numpy as np


IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
VIDEO_EXTS = {".mp4", ".avi", ".mov", ".mkv"}


def compute_md5(file_path: Path, chunk_size: int = 65536) -> str:
    """Compute a streaming MD5 checksum used for exact duplicate detection.

    :param file_path: Path to the file to read in binary mode.
    :param chunk_size: Size of each read in bytes.
    :returns: Lowercase hexadecimal MD5 checksum.
    """
    hasher = hashlib.md5()
    with open(file_path, "rb") as f:
        while chunk := f.read(chunk_size):
            hasher.update(chunk)
    return hasher.hexdigest()


def inspect_image(file_path: Path) -> dict:
    """Decode an image and check whether its RGB channels contain different data.

    :param file_path: Path to an image file, including Unicode names.
    :returns: Readability, dimensions, channel count, and true-color flag. Unreadable images return
        zero dimensions.
    """
    try:
        buf = np.fromfile(str(file_path), dtype=np.uint8)
        img = cv2.imdecode(buf, cv2.IMREAD_UNCHANGED)
        if img is None:
            return {"readable": False, "width": 0, "height": 0, "channels": 0, "is_true_rgb": False}
        h, w = img.shape[:2]
        c = 1 if img.ndim == 2 else img.shape[2]
        is_true_rgb = False
        if c >= 3:
            b, g, r = img[:, :, 0], img[:, :, 1], img[:, :, 2]
            is_true_rgb = not (np.array_equal(b, g) and np.array_equal(g, r))
        return {"readable": True, "width": w, "height": h, "channels": c, "is_true_rgb": is_true_rgb}
    except Exception:
        return {"readable": False, "width": 0, "height": 0, "channels": 0, "is_true_rgb": False}


def inspect_video(file_path: Path) -> dict:
    """Read video stream metadata and release the capture object.

    :param file_path: Path to the video file.
    :returns: Readability, resolution, rounded frame rate, and reported frame count.
    """
    cap = cv2.VideoCapture(str(file_path))
    if not cap.isOpened():
        return {"readable": False, "width": 0, "height": 0, "fps": 0.0, "frame_count": 0}
    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fps = float(cap.get(cv2.CAP_PROP_FPS))
    frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    cap.release()
    return {"readable": frames > 0, "width": w, "height": h, "fps": round(fps, 2), "frame_count": frames}


def run_inventory(source_dir: Path, output_csv: Path) -> None:
    """Walk the source tree and inventory supported images and videos without altering media files.

    :param source_dir: Root of the raw media tree.
    :param output_csv: CSV destination for relative paths, labels, hashes, and media properties when
        rows exist.
    """
    rows = []
    for root, _, files in os.walk(source_dir):
        for fname in sorted(files):
            fpath = Path(root) / fname
            ext = fpath.suffix.lower()
            if ext not in IMAGE_EXTS and ext not in VIDEO_EXTS:
                continue

            rel_path = fpath.relative_to(source_dir).as_posix()
            raw_label = fpath.parent.name
            size_bytes = fpath.stat().st_size
            md5 = compute_md5(fpath) if size_bytes > 0 else ""

            if ext in IMAGE_EXTS:
                meta = inspect_image(fpath)
                media_type = "image"
            else:
                meta = inspect_video(fpath)
                media_type = "video"

            rows.append({
                "relative_path": rel_path,
                "raw_label": raw_label,
                "media_type": media_type,
                "size_bytes": size_bytes,
                "md5": md5,
                "readable": meta["readable"],
                "width": meta["width"],
                "height": meta["height"],
                "channels": meta.get("channels", 3),
                "is_true_rgb": meta.get("is_true_rgb", True),
                "fps": meta.get("fps", 0.0),
                "frame_count": meta.get("frame_count", 1),
            })

    output_csv.parent.mkdir(parents=True, exist_ok=True)
    if rows:
        with open(output_csv, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)
    print(f"[inventory] Scanned {len(rows)} media files -> {output_csv}")


def main() -> None:
    """Read source and output paths from the CLI and produce the dataset inventory."""
    parser = argparse.ArgumentParser(description="Signova Media Inventory Tool")
    parser.add_argument("--source", type=Path, required=True, help="Root directory of raw dataset")
    parser.add_argument("--output", type=Path, required=True, help="Output inventory CSV path")
    args = parser.parse_args()
    run_inventory(args.source, args.output)


if __name__ == "__main__":
    main()
