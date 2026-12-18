# Stress-Specific Metrics and Decision Boundaries

## Drought

Primary:

- `recovery_senescent_ratio`: lower is better.

Supporting:

- immediate damage = `post - pre`;
- recovery gain = `post - recovery`;
- recovery index = `recovery gain / immediate damage` when immediate damage is positive;
- change relative to the concurrent CK.

The automatic grade is supporting output. Preserve the top of the plant and drooping lower leaves; fixed top or bottom cuts can systematically remove tissue.

## Cold

Primary draft proxy:

- combined visible-damage ratio from the image analyzer; lower is better.

Supporting/manual:

- `leaf_tip_score`;
- `dead_leaf_ratio`;
- yellowing/chlorosis notes;
- recovery observations.

The current draft does not have a validated split between chlorosis and necrosis. Automatic grading is disabled until an expert approves cold-specific rules and the image classifier separates these classes adequately.

## Flood

Primary:

- `survival_rate = plant_count_alive / plant_count_total` after drainage and recovery.
- Immediate damage = `pre - post`; recovery gain = `recovery - post`, both using survival rates.

Supporting:

- `new_leaf_score`;
- `stem_green_score`;
- green recovery;
- survival timing and notes.

Use the per-pot plant counts to establish survival. Batch analysis reads the count-derived `survival_rate` column or `primary_value` paired with `primary_metric=survival_rate`. The flood mapping to grades remains draft until expert review.

## Cross-Stress Rules

- One stress type per run.
- One standard per run.
- Never rank drought, cold, and flood treatments on one common scale.
- Never treat 1/3/5/7/9 as equivalent across stress types.
- Cross-batch analysis must be stratified by `stress_type`.
