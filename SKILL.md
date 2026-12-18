---
name: rice-abiotic-stress-survey
description: Analyze rice drought, cold, and flood stress experiments with reviewed labels, stable pot identities, required front photos and optional top views, image quality control, and batch validation. Keep stress-specific grades and camera-view measurements separate.
metadata:
  short-description: Rice drought, cold, and flood stress survey
  version: 0.3.6-alpha
  maturity: pilot
---

# Rice Abiotic Stress Survey

Use this skill for rice drought-, cold-, or flood-resistance experiments that combine images, timepoints, a concurrent CK, and optional per-plant observations. Produce reproducible exploratory metrics first; only produce grades when the selected stress-specific standard is approved for that use.

This skill supersedes the drought-only `rice-drought-survey` workflow. Keep `rice-drought-survey` installed only for backward compatibility. It also supports phase-aware OCR label recognition and safe image renaming before analysis.

## Shared Workflow, Separate Standards

Share the engineering workflow across stress types:

- image normalization and pot cropping;
- green/senescent visible-tissue ratios;
- manifest and observation validation;
- quality flags and mask review;
- pre/post/recovery summaries;
- concurrent-CK comparisons;
- cross-batch analysis.

Do not share biological grades or thresholds across stress types. A drought grade 3, cold grade 3, and flood grade 3 do not represent the same biological level.

## Choose the Stress Type First

Load exactly one standard per run:

- `assets/standards/drought.json`
- `assets/standards/cold-draft.json`
- `assets/standards/flood-draft.json`

Rules:

- `drought`: primary metric is `senescent_ratio`; continuous values drive comparison.
- `cold`: the current image analyzer supplies a combined visible-damage proxy. Automatic grading is disabled in the draft standard. Continuous-metric analysis does not require grades; producing grades requires `manual_grade` or an expert-approved cold rule set.
- `flood`: primary metric is `survival_rate` from `plant_count_alive / plant_count_total`. Image ratios are supporting evidence only.

Do not reinterpret `senescent_ratio` as a validated chlorosis/necrosis split. Do not infer flood survival from green pixels alone.

## Reviewed Labels, Copy Plans, and Pot Identity

Read `references/label-renaming.md` when organizing field photos or resolving handwritten treatment numbers. Keep a per-batch number-to-treatment mapping using `assets/handwritten-map-template.csv`. A handwritten label such as `一-R` identifies a particular pot; L/M/R are stable identities read from each pot, never inferred from fixed picture positions. Printed labels remain optional; their existing generator is described in `references/label-print-tool.md`.

Generate candidates first, then edit the per-pot preview identified by the run summary or `latest_preview.json`: verify treatment, phase, stable `pot_id`, and that photo's crop; mark confirmed rows `approved`. Apply with `-ApplyPlan <reviewed.csv> -Mode copy`. Applying consumes the edited plan without rerunning OCR; bare `-Apply` and `move` are rejected. The root `rename_preview.csv` is created only once and never overwrites existing edits. Keep the reviewed plan and its original `runs/<plan_id>/input_snapshot.json` together under the same output directory.

Phase comes from folder/filename or an explicit correction in the reviewed plan, never plant appearance. Keep output separate from the input tree. Every approved pot row requires a positive original-pixel crop, including a full-image rectangle for a single pot; an OCR text box is not the plant crop. Missing/ambiguous identity stays pending. Any unresolved row blocks copying its source photo. Exclude rows explicitly instead of deleting frozen input photos from the plan. OCR confidence is label-specific evidence, not accuracy or approval. Synthetic font tests do not establish real handwriting performance.

Use the successful apply run's `manifest.csv` for analysis, check any pending/conflicting/failed rows, and retain the plan plus run-specific results. A partial manifest does not establish a complete experiment. Replaying the same plan must not create additional copies.

## Required Inputs

Use the manifest generated from the reviewed copy plan, or prepare one from `assets/manifest-template.csv`. Required fields:

- `sample_id`, `stress_type`, `batch_id`;
- `plot_id`, `treatment_name`, `is_ck`, `pot_id`;
- `timepoint` with `pre`, `post`, and `recovery`;
- `image_path`.

Use `view_angle=front` for the required frontal photo and `view_angle=top` for an optional overhead photo. Omitted/blank angles in legacy tables mean `front`; explicit invalid angles must be corrected. For each submitted pot/timepoint, require exactly one front and at most one top. Keep the same stable pot ID across both views, with a distinct sample ID and independently reviewed crop per image. Read `references/multi-view.md` when both angles are supplied.

Front views alone drive primary grades, treatment summaries, paired changes, and replicate counts. Top views produce separate supplementary measurements; never average camera angles or count them as independent pots. Missing top views are allowed. A top view without its corresponding front blocks analysis. The current feature does not perform 3D reconstruction or automatic cross-view plant matching.

Use `assets/observations-template.csv` when manual scores or plant counts are available. Flood runs require `plant_count_total` and `plant_count_alive`. Stable `pot_id` values across timepoints are required for pot-level models.

## Workflow

1. Inspect any supplied rubric or scoring table with `view_image` when it is a scan or table.
2. Map it to a stress-specific JSON standard. Preserve `threshold_status` as `draft_requires_expert_confirmation` unless the expert has explicitly approved numeric thresholds.
3. Validate the standard:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$env:CODEX_HOME\skills\rice-abiotic-stress-survey\scripts\validate-standard.ps1" -StandardPath "C:\path\standard.json"
```

4. Build the manifest and optional observations CSV. For multiple pots in one image, create one row per pot with an explicit crop rectangle; for two camera angles, add a row per pot/view. The survey preflight rejects invalid identity/crop/view data and reports missing phases or CK before analysis; resolve those warnings before interpreting paired recovery or CK effects.
5. Run the stress-specific survey:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$env:CODEX_HOME\skills\rice-abiotic-stress-survey\scripts\run-survey.ps1" `
  -ManifestPath "C:\path\manifest.csv" `
  -StandardPath "C:\path\standard.json" `
  -ObservationsCsv "C:\path\observations.csv" `
  -OutputDir "C:\path\output" `
  -AnalysisEngine builtin `
  -MaxWidth 1600 `
  -NeighborRadius 5
```

6. Inspect the generated masks and `needs_review` rows. Check the top of the plant, drooping leaves, soil, pot walls, shadows, and dead tissue.
7. Use continuous metrics for ranking. Treat grade labels as supporting output, especially under draft thresholds.
8. For multiple independent batches, consolidate the metrics and run:

```powershell
python "$env:CODEX_HOME\skills\rice-abiotic-stress-survey\scripts\batch-stress-analysis.py" `
  --input "C:\path\batch_metrics.csv" `
  --output "C:\path\batch_results"
```

One `stress_type` per batch analysis run. Do not pool drought, cold, and flood endpoints.

## Stress-Specific Endpoints

| Stress | Primary endpoint | Supporting endpoints | Required caution |
|---|---|---|---|
| Drought | Post-recovery senescent ratio | Immediate damage, recovery gain, recovery index, CK-relative change | Preserve top tips and drooping lower leaves; grades are secondary |
| Cold | Combined visible-damage ratio until a validated chlorosis/necrosis split exists | Leaf-tip score, dead-leaf ratio, recovery | Automatic grading is disabled in the draft standard |
| Flood | Post-drainage survival rate | New-leaf score, stem greenness, green recovery | Count surviving plants per pot; images cannot establish survival alone |

When all three phases exist, calculate changes on the primary endpoint. For drought and cold, immediate damage is `post - pre` and recovery gain is `post - recovery`. For flood, immediate damage is `pre - post` and recovery gain is `recovery - post`, using survival rates. The recovery index divides recovery gain by immediate damage when immediate damage is positive. CK-relative change is `(treatment - concurrent CK) / concurrent CK` when the denominator is nonzero.

`plot_summary.csv` groups front observations by `batch_id`, `plot_id`, and `timepoint`. The primary rank uses the original recovery endpoint. Changes across phases and relative to CK are separate outputs.

## Independent-Batch Validation

- At least two independent batches are required for cross-batch analysis; three are preferred.
- Each batch must repeat the full treatment panel and include its own concurrent CK.
- Do not split one batch into pseudo-batches.
- Report batch-specific ranks, pairwise rank consistency, top-tier stability, CK direction, and treatment-by-batch interaction.
- If interaction is material, report batch-specific results rather than one pooled ranking.

## Non-Negotiable Checks

- Never apply a drought threshold to cold or flood data.
- Never compare 1/3/5/7/9 values across stress types.
- Never infer flood survival from green pixels alone.
- Never assign automatic cold grades from the current combined damage proxy.
- Never hide missing plant counts, missing CK, low-pixel samples, or mask disagreement.
- Never derive stable pot identity from picture position or use unreviewed OCR candidates as approved copy instructions.
- Never replace a missing front photo with a top photo, or treat two angles of one pot as two biological replicates.
- Preserve raw images, normalized images, masks, standards, parameter versions, and output paths.
- Formal results require independent batches and expert blind review.

## References

- `references/中文使用说明.md`: Chinese quick-start and operating notes.
- `references/label-renaming.md`: batch mappings, handwritten labels, per-pot review, frozen copy plans, and execution records.
- `references/multi-view.md`: required front/optional top photos, per-view identity/crops, supplementary outputs, and replicate-count rules.
- `references/label-print-tool.md`: optional GUI label generator and A4 print layout.
- `references/stress-specific-metrics.md`: endpoint definitions and decision boundaries.
- `references/methodology.md`: image metrics, grading limits, and confidence.
- `references/pilot-test-plan.md`: pilot and validation stages.
- `references/external-tools.md`: PlantCV, ImageJ, Assess, and external JSON adapters.
