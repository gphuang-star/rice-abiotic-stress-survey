#!/usr/bin/env python
"""Batch OCR for sample labels using locally configured PaddleOCR models."""

from __future__ import annotations

import argparse
import json
import os
import re
from pathlib import Path

os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")

import numpy as np
from PIL import Image
from paddleocr import PaddleOCR


IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff"}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True, help="Image file or directory")
    parser.add_argument("--output", required=True)
    parser.add_argument(
        "--autoric-root",
        default=os.environ.get("RICE_AUTO_RICE_ROOT", ""),
    )
    parser.add_argument("--model-root", default=os.environ.get("RICE_OCR_MODEL_ROOT", ""))
    parser.add_argument("--roi", help="Optional x,y,width,height region for OCR")
    parser.add_argument("--min-score", type=float, default=0.0)
    parser.add_argument(
        "--text-pattern",
        default=r"[A-Za-z0-9\u4e00-\u9fff][A-Za-z0-9\u4e00-\u9fff._-]*",
    )
    return parser.parse_args()


def collect_images(input_path: Path):
    if input_path.is_file():
        return [input_path]
    return sorted(
        path
        for path in input_path.rglob("*")
        if path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS
    )


def parse_roi(value):
    if not value:
        return None
    parts = [int(part.strip()) for part in value.split(",")]
    if len(parts) != 4:
        raise ValueError("--roi must be x,y,width,height")
    return tuple(parts)


def main() -> int:
    args = parse_args()
    if args.model_root:
        root = Path(args.model_root)
    elif args.autoric_root:
        root = Path(args.autoric_root) / "resources" / "inference"
    else:
        raise ValueError("OCR models not configured. Pass --model-root or --autoric-root.")
    det_dir = root / "ch_PP-OCRv3_det_infer"
    rec_dir = root / "ch_PP-OCRv3_rec_infer"
    cls_dir = root / "ch_ppocr_mobile_v2.0_cls_infer"

    for required in (det_dir, rec_dir, cls_dir):
        if not required.exists():
            raise FileNotFoundError(f"OCR model directory not found: {required}")

    ocr = PaddleOCR(
        use_angle_cls=False,
        lang="ch",
        det_model_dir=str(det_dir),
        rec_model_dir=str(rec_dir),
        cls_model_dir=str(cls_dir),
        use_gpu=False,
        show_log=False,
    )

    roi = parse_roi(args.roi)
    pattern = re.compile(args.text_pattern)
    records = []

    for image_path in collect_images(Path(args.input)):
        with image_path.open("rb") as handle:
            image = Image.open(handle).convert("RGB")
            if roi:
                x, y, width, height = roi
                image = image.crop((x, y, x + width, y + height))
            array = np.asarray(image)

        raw_result = ocr.ocr(array, cls=False)
        lines = []
        if raw_result:
            for page in raw_result:
                for item in page or []:
                    box, (text, score) = item
                    text = str(text).strip()
                    score = float(score)
                    if score < args.min_score:
                        continue
                    if not pattern.search(text):
                        continue
                    lines.append(
                        {
                            "text": text,
                            "score": score,
                            "box": [[int(x), int(y)] for x, y in box],
                        }
                    )

        lines.sort(key=lambda item: item["score"], reverse=True)
        records.append(
            {
                "image_path": str(image_path.resolve()),
                "image_name": image_path.name,
                "best_label": lines[0]["text"] if lines else "",
                "best_score": lines[0]["score"] if lines else 0.0,
                "texts": lines,
            }
        )

    output_path = Path(args.output).resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(records, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(json.dumps(records, ensure_ascii=False, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
