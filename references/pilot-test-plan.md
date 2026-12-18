# Pilot and Validation Plan

## Stage 1: Standard Validation

- Confirm the stress type and written rubric.
- Populate a stress-specific standard.
- Run `validate-standard.ps1`.
- Keep draft thresholds explicit.
- For cold, obtain a manual grade set before enabling automatic grading.

## Stage 2: Single-Batch Pilot

- Use at least 30 representative samples per stress type when available.
- Include controls and the full range of damage.
- Produce masks and continuous metrics.
- Review top tips, drooping leaves, pot/soil false positives, and low-pixel samples.
- Compare expert grades with automated endpoints.
- For the optional top-view workflow, verify same-pot pairing and each view's own crop. Confirm primary front metrics/counts are unchanged when top photos are added or omitted. An orphan top, invalid angle, or duplicate same-angle record must stop analysis; synthetic workflow tests do not establish real double-view segmentation accuracy.

## Stage 3: Stress-Specific Calibration

- Drought: calibrate senescence/dead-leaf endpoints and recovery.
- Cold: separate chlorosis, necrosis, and leaf-tip damage; validate before automatic grades.
- Flood: validate per-plant survival counts and recovery indicators; keep image ratios as supporting evidence.
- Freeze the standard and analyzer version after calibration.

## Stage 4: Independent-Batch Validation

- At least two independent batches, preferably three.
- Same treatment panel and a concurrent CK in every batch.
- Stable batch and pot IDs.
- Report batch-specific ranks, pairwise Spearman, top-tier stability, CK direction, and treatment-by-batch interaction.
- Do not turn one batch into pseudo-batches.

## Stage 5: Expert Blind Review

- Use blinded assessors.
- Compare automated output with expert grades and continuous severity.
- Report disagreement and boundary cases.
- Do not claim a final resistance grade before this stage.
