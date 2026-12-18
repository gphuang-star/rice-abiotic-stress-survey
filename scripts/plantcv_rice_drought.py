#!/usr/bin/env python
"""PlantCV-based rice drought tissue measurement for the survey skill."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import cv2
import numpy as np
from plantcv import plantcv as pcv


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--mask", required=True)
    parser.add_argument("--sample-id", required=True)
    parser.add_argument("--max-width", type=int, default=900)
    parser.add_argument("--exclude-bottom-percent", type=float, default=0.0)
    parser.add_argument("--crop-x", type=int, default=0)
    parser.add_argument("--crop-y", type=int, default=0)
    parser.add_argument("--crop-width", type=int, default=0)
    parser.add_argument("--crop-height", type=int, default=0)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    image_path = Path(args.image).resolve()
    output_path = Path(args.output).resolve()
    mask_path = Path(args.mask).resolve()

    encoded = np.fromfile(str(image_path), dtype=np.uint8)
    image_bgr = cv2.imdecode(encoded, cv2.IMREAD_COLOR)
    if image_bgr is None:
        raise RuntimeError(f"Could not read image: {image_path}")
    image = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2RGB)
    image = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)

    if args.crop_width > 0 and args.crop_height > 0:
        x = max(0, min(args.crop_x, image.shape[1] - 1))
        y = max(0, min(args.crop_y, image.shape[0] - 1))
        width = min(args.crop_width, image.shape[1] - x)
        height = min(args.crop_height, image.shape[0] - y)
        image = image[y:y + height, x:x + width]

    height, width = image.shape[:2]
    if width > args.max_width:
        scale = args.max_width / float(width)
        image = cv2.resize(
            image,
            (args.max_width, max(1, int(round(height * scale)))),
            interpolation=cv2.INTER_AREA,
        )

    saturation = pcv.rgb2gray_hsv(rgb_img=image, channel="s")
    plant_mask = pcv.threshold.otsu(gray_img=saturation, object_type="light")
    plant_mask = pcv.fill(bin_img=plant_mask, size=80)

    rgb = image.astype(np.int16)
    r = rgb[:, :, 0]
    g = rgb[:, :, 1]
    b = rgb[:, :, 2]
    maximum = np.maximum.reduce([r, g, b])
    minimum = np.minimum.reduce([r, g, b])
    saturation_value = maximum - minimum

    green = (
        (g > 40)
        & (g > r * 1.02)
        & (g > b * 1.04)
        & (saturation_value >= 18)
        & (plant_mask > 0)
    )
    senescent = (
        (r > b + 12)
        & (((r + g) / 2.0) > 45.0)
        & (saturation_value >= 20)
        & (~green)
    )

    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (11, 11))
    candidate = cv2.dilate(green.astype(np.uint8), kernel, iterations=1) > 0
    senescent = senescent & candidate

    effective_height = max(1, image.shape[0] - int(round(image.shape[0] * args.exclude_bottom_percent)))
    if effective_height < image.shape[0]:
        green[effective_height:, :] = False
        senescent[effective_height:, :] = False

    green_count = int(np.count_nonzero(green))
    senescent_count = int(np.count_nonzero(senescent))
    plant_count = green_count + senescent_count
    green_ratio = float(green_count / plant_count) if plant_count else 0.0
    senescent_ratio = float(senescent_count / plant_count) if plant_count else 0.0

    mask = np.zeros((image.shape[0], image.shape[1], 3), dtype=np.uint8)
    mask[green] = (35, 138, 27)
    mask[senescent] = (43, 75, 217)
    mask_path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(mask_path), mask)

    result = {
        "schema_version": "1.0",
        "tool": "plantcv",
        "sample_id": args.sample_id,
        "image_path": str(image_path),
        "green_ratio": green_ratio,
        "senescent_ratio": senescent_ratio,
        "green_pixels": green_count,
        "senescent_pixels": senescent_count,
        "plant_pixels": plant_count,
        "width": int(image.shape[1]),
        "height": int(image.shape[0]),
        "exclude_bottom_percent": args.exclude_bottom_percent,
        "crop": {
            "x": args.crop_x,
            "y": args.crop_y,
            "width": args.crop_width,
            "height": args.crop_height,
        },
        "artifacts": {"mask": str(mask_path)},
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())