#!/usr/bin/env python
"""Validate stable pot identities and original-pixel crops before analysis.

Partial timepoint panels remain usable: missing phases or concurrent CK are
reported as warnings, while ambiguous identities and invalid crops are errors.
This preflight reads image headers/content but never modifies source images.
"""

import argparse
import csv
import json
import re
from collections import defaultdict
from pathlib import Path

from PIL import Image


REQUIRED_FIELDS = (
    "sample_id", "stress_type", "batch_id", "plot_id", "treatment_name",
    "is_ck", "pot_id", "timepoint", "image_path",
)
PHASES = ("pre", "post", "recovery")
VIEW_ANGLES = ("front", "top")
CROP_FIELDS = ("crop_x", "crop_y", "crop_width", "crop_height")


def _key(value):
    # Analysis artifacts are filenames on Windows, where case does not provide
    # a distinct identity. Treat case-only duplicates as ambiguous everywhere.
    return str(value).strip().casefold()


def _integer(value):
    if not re.fullmatch(r"[+-]?\d+", str(value).strip()):
        raise ValueError("expected an integer")
    return int(value)


def validate_manifest(manifest_path, stress_type):
    manifest_path = Path(manifest_path).resolve()
    errors = []
    warnings = []
    result = {
        "schema_version": "1.1",
        "manifest_path": str(manifest_path),
        "stress_type": stress_type,
        "sample_count": 0,
        "primary_sample_count": 0,
        "supplementary_sample_count": 0,
        "valid": False,
        "error_count": 0,
        "warning_count": 0,
        "errors": errors,
        "warnings": warnings,
        "coverage": [],
        "pot_coverage": [],
        "view_coverage": [],
    }

    def issue(target, code, message, row=None, sample_id=""):
        entry = {"code": code, "message": message}
        if row is not None:
            entry["row"] = row
        if sample_id:
            entry["sample_id"] = sample_id
        target.append(entry)

    def finish():
        result["error_count"] = len(errors)
        result["warning_count"] = len(warnings)
        result["valid"] = not errors
        return result

    if stress_type not in ("drought", "cold", "flood"):
        issue(errors, "invalid_stress_type", "Expected drought, cold, or flood.")
        return finish()
    try:
        with manifest_path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            headers = reader.fieldnames or []
            missing = [field for field in REQUIRED_FIELDS if field not in headers]
            if missing:
                issue(errors, "missing_columns", "Required columns missing: " + ", ".join(missing))
                return finish()
            rows = list(reader)
    except (OSError, UnicodeError, csv.Error) as exc:
        issue(errors, "manifest_read_error", str(exc))
        return finish()

    result["sample_count"] = len(rows)
    if not rows:
        issue(errors, "empty_manifest", "The manifest contains no samples.")
        return finish()

    seen_samples = {}
    seen_pot_phases = {}
    pot_metadata = {}
    plot_metadata = {}
    pot_phases = defaultdict(set)
    batch_phases = defaultdict(set)
    batch_ck_phases = defaultdict(set)
    batch_pots = defaultdict(set)
    image_rows = defaultdict(list)
    image_sizes = {}
    pot_phase_views = defaultdict(dict)
    pot_phase_labels = {}

    for row_number, raw_row in enumerate(rows, 2):
        if None in raw_row:
            issue(errors, "malformed_row", "More CSV values than columns; quote fields containing commas.", row_number)
        row = {field: (str(value).strip() if value is not None else "")
               for field, value in raw_row.items() if field is not None}
        sample = row.get("sample_id", "")
        missing = [field for field in REQUIRED_FIELDS if not row.get(field)]
        if missing:
            issue(errors, "missing_values", "Required values missing: " + ", ".join(missing), row_number, sample)
        if sample:
            sample_key = _key(sample)
            if sample_key in seen_samples:
                issue(errors, "duplicate_sample_id", "sample_id duplicates row %s (case-insensitive)." % seen_samples[sample_key], row_number, sample)
            else:
                seen_samples[sample_key] = row_number
            # sample_id becomes an artifact filename in run-survey.ps1.
            if (sample in (".", "..") or re.search(r'[<>:"/\\|?*\x00-\x1f]', sample)
                    or sample.endswith((".", " "))):
                issue(errors, "unsafe_sample_id", "sample_id must be a safe filename component.", row_number, sample)

        if row.get("stress_type") != stress_type:
            issue(errors, "stress_type_mismatch", "Manifest stress_type must match the selected standard (%s)." % stress_type, row_number, sample)
        phase = row.get("timepoint", "")
        if phase not in PHASES:
            issue(errors, "invalid_timepoint", "timepoint must be pre, post, or recovery.", row_number, sample)
        view = row.get("view_angle", "").lower() or "front"
        if view not in VIEW_ANGLES:
            issue(errors, "invalid_view_angle", "view_angle must be front or top; blank legacy values mean front.", row_number, sample)
        else:
            result["primary_sample_count" if view == "front" else "supplementary_sample_count"] += 1
        ck = row.get("is_ck", "")
        if ck not in ("0", "1"):
            issue(errors, "invalid_is_ck", "is_ck must be 0 or 1.", row_number, sample)

        batch = row.get("batch_id", "")
        pot = row.get("pot_id", "")
        plot = row.get("plot_id", "")
        if batch and pot:
            pot_key = (_key(batch), _key(pot))
            if phase in PHASES and view in VIEW_ANGLES:
                phase_key = pot_key + (phase,)
                sample_key = phase_key + (view,)
                if sample_key in seen_pot_phases:
                    issue(errors, "duplicate_pot_timepoint", "Same batch_id + pot_id + timepoint + view_angle as row %s; select one reviewed photo per angle." % seen_pot_phases[sample_key], row_number, sample)
                else:
                    seen_pot_phases[sample_key] = row_number
                    pot_phase_views[phase_key][view] = sample
                    pot_phase_labels[phase_key] = (batch, pot, phase)
                if view == "front":
                    pot_phases[(batch, pot)].add(phase)
                    batch_phases[batch].add(phase)
                    if ck == "1":
                        batch_ck_phases[batch].add(phase)
            batch_pots[batch].add(pot)
            metadata = (_key(plot), row.get("treatment_name", ""), ck)
            if pot_key in pot_metadata and pot_metadata[pot_key] != metadata:
                issue(errors, "pot_identity_changed", "A stable pot_id changes plot_id, treatment_name, or is_ck across rows.", row_number, sample)
            else:
                pot_metadata[pot_key] = metadata
        if batch and plot:
            plot_key = (_key(batch), _key(plot))
            metadata = (row.get("treatment_name", ""), ck)
            if plot_key in plot_metadata and plot_metadata[plot_key] != metadata:
                issue(errors, "plot_mapping_changed", "The batch's plot_id maps to different treatment_name/is_ck values.", row_number, sample)
            else:
                plot_metadata[plot_key] = metadata

        if not row.get("image_path"):
            continue
        image_path = Path(row["image_path"])
        if not image_path.is_absolute():
            image_path = manifest_path.parent / image_path
        image_path = image_path.resolve()
        image_key = _key(image_path)
        crop = None
        try:
            values = [row.get(field, "") for field in CROP_FIELDS]
            # The legacy all-zero crop means the whole image for a single pot.
            crop = tuple(_integer(value) if value else 0 for value in values)
            x, y, width, height = crop
            if min(crop) < 0:
                raise ValueError("Crop values cannot be negative.")
            if bool(width) != bool(height):
                raise ValueError("crop_width and crop_height must both be positive, or both zero.")
            if width == 0 and (x != 0 or y != 0):
                raise ValueError("A whole-image crop must use x=y=width=height=0.")
        except (ValueError, TypeError) as exc:
            issue(errors, "invalid_crop", str(exc), row_number, sample)
            crop = None
        image_rows[image_key].append((row_number, sample, crop))

        if image_key not in image_sizes:
            try:
                with Image.open(str(image_path)) as image:
                    image_sizes[image_key] = image.size
                    image.verify()
            except Exception as exc:
                image_sizes[image_key] = None
                issue(errors, "image_read_error", "%s: %s" % (image_path, exc), row_number, sample)
        size = image_sizes[image_key]
        if size and crop and crop[2] > 0:
            x, y, width, height = crop
            if x + width > size[0] or y + height > size[1]:
                issue(errors, "crop_out_of_bounds", "Crop exceeds the original image dimensions %sx%s." % size, row_number, sample)

    for phase_key, views in sorted(pot_phase_views.items()):
        batch, pot, phase = pot_phase_labels[phase_key]
        result["view_coverage"].append({
            "batch_id": batch, "pot_id": pot, "timepoint": phase,
            "front_sample_id": views.get("front", ""), "top_sample_id": views.get("top", ""),
            "has_top": "top" in views,
        })
        if "front" not in views:
            issue(errors, "top_requires_front", "Top photo for %s / %s / %s requires a front photo of the same pot and timepoint." % (batch, pot, phase), sample_id=views.get("top", ""))

    for image_key, references in image_rows.items():
        if len(references) > 1:
            used_crops = {}
            for row_number, sample, crop in references:
                if crop is None or crop[2] <= 0 or crop[3] <= 0:
                    issue(errors, "shared_image_requires_crop", "Every pot referencing a shared photo needs an explicit positive crop_width/crop_height.", row_number, sample)
                elif crop in used_crops:
                    issue(errors, "duplicate_pot_crop", "Different pots share the identical crop from row %s." % used_crops[crop], row_number, sample)
                else:
                    used_crops[crop] = row_number

    for batch in sorted(batch_pots):
        present = batch_phases[batch]
        missing_phases = [phase for phase in PHASES if phase not in present]
        missing_ck = [phase for phase in PHASES if phase in present and phase not in batch_ck_phases[batch]]
        result["coverage"].append({
            "batch_id": batch, "pot_count": len(batch_pots[batch]),
            "phases_present": [phase for phase in PHASES if phase in present],
            "missing_phases": missing_phases,
            "missing_concurrent_ck_phases": missing_ck,
        })
        if missing_phases:
            issue(warnings, "missing_batch_phases", "Batch %s is missing phases: %s; paired recovery conclusions require the relevant phases." % (batch, ", ".join(missing_phases)))
        if missing_ck:
            issue(warnings, "missing_concurrent_ck", "Batch %s has no concurrent CK for: %s; CK-relative conclusions are unavailable there." % (batch, ", ".join(missing_ck)))
    for (batch, pot), present in sorted(pot_phases.items()):
        missing_phases = [phase for phase in PHASES if phase not in present]
        result["pot_coverage"].append({"batch_id": batch, "pot_id": pot, "missing_phases": missing_phases})
        if missing_phases:
            issue(warnings, "missing_pot_phases", "Pot %s / %s is missing: %s." % (batch, pot, ", ".join(missing_phases)))
    return finish()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--stress-type", required=True, choices=("drought", "cold", "flood"))
    parser.add_argument("--output", help="Optional validation JSON path; no files are created without it.")
    args = parser.parse_args()
    result = validate_manifest(Path(args.manifest), args.stress_type)
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        output = Path(args.output).resolve()
        if output.suffix.lower() != ".json":
            parser.error("--output must be a .json report, not a photo or CSV")
        if output == Path(args.manifest).resolve():
            parser.error("--output must not overwrite the input manifest")
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(text, encoding="utf-8")
    # ASCII JSON survives Windows console code pages; the saved report remains
    # readable UTF-8. PowerShell parses the escaped strings back to Unicode.
    print(json.dumps(result, ensure_ascii=True, indent=2))
    return 0 if result["valid"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
