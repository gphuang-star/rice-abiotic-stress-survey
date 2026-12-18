# Methodology and Limits

## Shared Image Metrics

The built-in analyzer estimates two visible-tissue ratios:

- `green_ratio`: green plant pixels divided by green plus senescent plant pixels;
- `senescent_ratio`: yellow/brown plant pixels divided by green plus senescent plant pixels.

A green-dilated candidate region reduces false brown detections from pots, soil, and background. Review masks because lighting, shadows, red-brown pots, overlapping leaves, and camera angle can change the ratios.

## Stress-Specific Meaning

- Drought: `senescent_ratio` is a visible senescence/dead-leaf proxy.
- Cold: `senescent_ratio` is a temporary combined visible-damage proxy until chlorosis and necrosis are separately validated.
- Flood: `survival_rate` from per-plant counts is the primary endpoint. Color ratios are supporting evidence only.

Do not interpret the same numeric ratio as the same biological process across stress types.

## Qualitative Features

Manual fields such as `rolling_score`, `wilting_score`, `leaf_tip_score`, `dead_leaf_ratio`, `new_leaf_score`, and `stem_green_score` are not reliably measured by the built-in color analyzer. Supply them through an observations CSV or a validated external model. Use and record an explicit scale; do not assume another tool uses the same scale.

## Grade Selection

The grading engine uses one stress-specific JSON standard at a time. A grade rule must include `value_min` and `value_max`, use one standard's units, and preserve `threshold_status`. Draft standards are decision support only.

The current `cold-draft.json` deliberately disables automatic grading. The current flood draft requires per-plant survival counts. A drought threshold must never be applied to cold or flood data.

## Sampling Rules

- One image is one sample unless crop rectangles define separate samples.
- For multiple pots in one photo, use a manifest row per pot.
- A stable `pot_id` must persist across pre/post/recovery when pot-level change or pairing is required.
- Separate a batch by its own experimental run, not by camera folder or pot position.
- Do not merge materials, plots, stress types, or treatments into one sample.

## Confidence and Review

Confidence is a workflow heuristic, not a statistical probability. It decreases near a grade boundary. `needs_review=true` means a human should inspect the raw image, mask, observations, and standard boundary. The review reason remains in `review_reason`.

## Validation Guidance

1. Have an expert independently grade 30-50 representative samples per stress type for a pilot, and 100-300 before final calibration when possible.
2. Compare continuous endpoints and grades with expert judgment.
3. Report agreement, confusion between adjacent grades, and boundary cases.
4. Calibrate stress-specific thresholds or add a validated segmentation/model.
5. Freeze the standard, segmentation, analyzer, and model versions.
6. Repeat the validation when camera, background, growth stage, or protocol changes.
