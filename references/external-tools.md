# External Tool Integration

## Optional Configuration

Activate the environment containing OpenCV, NumPy, and PlantCV, or pass its executable to `run-plantcv.ps1 -PythonPath` or `run-survey.ps1 -PlantCvPython`. For ImageJ/Fiji, put the executable on PATH or pass `-ImageJPath`. Existing portable layouts can set `AGRIVISION_HOME`. Run `scripts/check-tools.ps1` to check the available components.

## Engine Order

1. `builtin`: default Windows engine. The survey uses Python and Pillow for manifest validation.
2. `plantcv`: optional automated engine.
3. `imagej`: manual review tool; automated macro adapter is experimental.
4. `measurement_json`: import from Assess, Leaf Doctor, or another external tool.
5. Assess 2.0: optional historical benchmark only.

Assess is not required for the skill.

## PlantCV Adapter

`scripts/run-plantcv.ps1` calls `scripts/plantcv_rice_stress.py` and writes the normalized measurement JSON expected by `run-survey.ps1`.

Example:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$env:CODEX_HOME\skills\rice-abiotic-stress-survey\scripts\run-plantcv.ps1" `
  -ImagePath "C:\data\S001.jpg" `
  -SampleId "S001" `
  -OutputJson "C:\data\out\S001.json" `
  -MaskPath "C:\data\out\S001.mask.png"
```

To let the survey runner invoke PlantCV directly, set `analysis_engine=plantcv` in the manifest or pass:

```powershell
-AnalysisEngine plantcv
```

PlantCV output includes:

- `green_ratio`
- `senescent_ratio`
- green, senescent, and plant pixel counts
- crop metadata
- mask path

FLIR thermal support is not installed. Use JPEG, PNG, or TIFF images.

## ImageJ Adapter

An ImageJ or Fiji installation can be used for manual inspection and interactive measurement.

`scripts/run-imagej.ps1` is experimental. The initial per-pixel macro was too slow for batch use. Keep ImageJ outside the default automated path until a native threshold-based macro passes timing and stability tests. Do not use the ImageJ adapter for large batches.

## Assess 2.0

Assess 2.0 is a commercial desktop application. It has no public cloud API and is not required by this skill.

If a licensed installation is available:

1. Process images in Assess.
2. Export CSV or another tabular result.
3. Normalize it with `scripts/import-tool-csv.ps1`.
4. Set `measurement_json` in the manifest.

Do not use GUI automation as the primary integration path.

## External Measurement Contract

```json
{
  "schema_version": "1.0",
  "tool": "assess",
  "sample_id": "S001",
  "green_ratio": 0.84,
  "senescent_ratio": 0.16,
  "rolling_score": 1.0,
  "wilting_score": 0.5
}
```

Only `sample_id` and the available measurement fields are required. External values override the built-in image measurements for that sample. They do not replace flood survival counts or other required observations.
