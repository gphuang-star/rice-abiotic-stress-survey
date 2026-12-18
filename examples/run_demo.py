"""Generate toy plant images and run the Windows survey without OCR."""

import argparse
import csv
import shutil
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw


REPO = Path(__file__).resolve().parents[1]
SIZE = (160, 180)
PHASES = ("pre", "post", "recovery")


def draw_plant(path, view, patch_height):
    """Draw a schematic silhouette, with yellow stripes adjacent to green tissue."""
    image = Image.new("RGB", SIZE, "#f5f5f5")
    draw = ImageDraw.Draw(image)
    green = "#25833a"
    ochre = "#b9a12d"
    if view == "front":
        draw.polygon([(55, 123), (105, 123), (97, 156), (63, 156)], fill="#68798c")
        draw.polygon([(80, 125), (36, 52), (58, 62), (86, 125)], fill=green)
        draw.polygon([(82, 125), (112, 52), (130, 40), (87, 125)], fill=green)
        draw.rectangle((75, 24, 85, 124), fill=green)
        if patch_height:
            draw.rectangle((82, 30, 85, 29 + patch_height), fill=ochre)
    else:
        draw.ellipse((43, 52, 117, 126), fill="#68798c")
        draw.polygon([(81, 82), (20, 52), (58, 89), (80, 96), (141, 125), (103, 89)], fill=green)
        draw.polygon([(72, 96), (50, 151), (81, 114), (88, 87), (111, 29), (83, 66)], fill=green)
        if patch_height:
            draw.rectangle((93, 89, 95, 96), fill=ochre)
    image.save(path)


def write_example(output_dir):
    photos = output_dir / "photos"
    photos.mkdir()
    rows = []
    for plot, is_ck, symptoms in (("CK", 1, (0, 63, 38)), ("T01", 0, (0, 35, 14))):
        pot = f"B01_{plot}_R"
        for phase, symptom in zip(PHASES, symptoms):
            angles = ("front", "top") if phase == "recovery" else ("front",)
            for view in angles:
                sample = f"{pot}_{phase}_{view}"
                relative_path = Path("photos") / f"{sample}.png"
                draw_plant(output_dir / relative_path, view, symptom)
                rows.append({
                    "sample_id": sample, "stress_type": "drought", "batch_id": "B01",
                    "plot_id": plot, "treatment_name": plot, "is_ck": is_ck, "pot_id": pot,
                    "timepoint": phase, "view_angle": view, "image_path": relative_path.as_posix(),
                    "crop_x": 0, "crop_y": 0, "crop_width": SIZE[0], "crop_height": SIZE[1],
                })

    manifest = output_dir / "manifest.csv"
    with manifest.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=REPO / "demo-output",
                        help="New directory for generated photos and survey results")
    options = parser.parse_args()
    powershell = shutil.which("powershell.exe")
    if not powershell:
        parser.error("Windows PowerShell (powershell.exe) is required by the built-in analyzer.")

    output_dir = options.output_dir.resolve()
    try:
        output_dir.mkdir(parents=True, exist_ok=False)
    except FileExistsError:
        parser.error(f"Output directory already exists. Choose a new path: {output_dir}")
    manifest = write_example(output_dir)
    result_dir = output_dir / "results"
    subprocess.run([
        powershell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
        str(REPO / "scripts" / "run-survey.ps1"),
        "-ManifestPath", str(manifest),
        "-StandardPath", str(REPO / "assets" / "standards" / "drought.json"),
        "-OutputDir", str(result_dir), "-AnalysisEngine", "builtin",
        "-ValidationPython", sys.executable,
    ], check=True, stdout=subprocess.DEVNULL)
    print("Synthetic survey: 6 primary front observations, 2 supplementary top observations, 2 pots.")
    print(result_dir / "plot_summary.csv")
    print(result_dir / "survey_result.json")


if __name__ == "__main__":
    main()
