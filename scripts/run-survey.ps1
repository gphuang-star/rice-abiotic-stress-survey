[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$ManifestPath,

    [Parameter(Mandatory = $true)]
    [string]$StandardPath,

    [string]$ObservationsCsv,

    [string]$OutputDir,

    [double]$ReviewConfidence = 0.70,

    [ValidateRange(320, 2400)]
    [int]$MaxWidth = 1600,

    [ValidateRange(2, 20)]
    [int]$NeighborRadius = 5,

    [ValidateSet('builtin','plantcv','imagej')]
    [string]$AnalysisEngine = 'builtin',

    [string]$AgriVisionHome = $env:AGRIVISION_HOME,

    [int]$ImageJMaxWidth = 600,

    [string]$ValidationPython,
    [string]$PlantCvPython,
    [string]$ImageJPath
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$scriptRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
. (Join-Path $scriptRoot 'resolve-python.ps1')
$analyzer = Join-Path $scriptRoot 'analyze-image.ps1'
$plantcvRunner = Join-Path $scriptRoot 'run-plantcv.ps1'
$imagejRunner = Join-Path $scriptRoot 'run-imagej.ps1'

if (-not (Test-Path -LiteralPath $ManifestPath -PathType Leaf)) { throw "Manifest not found: $ManifestPath" }
if (-not (Test-Path -LiteralPath $StandardPath -PathType Leaf)) { throw "Standard not found: $StandardPath" }
if (-not (Test-Path -LiteralPath $analyzer -PathType Leaf)) { throw "Image analyzer not found: $analyzer" }

$manifestFull = (Resolve-Path -LiteralPath $ManifestPath).Path
$standardFull = (Resolve-Path -LiteralPath $StandardPath).Path
$manifestDir = Split-Path -Parent $manifestFull
$standard = Get-Content -LiteralPath $standardFull -Raw -Encoding UTF8 | ConvertFrom-Json

$stressType = if ($standard.PSObject.Properties['stress_type']) { [string]$standard.stress_type } else { 'drought' }
$primaryMetric = if ($standard.PSObject.Properties['primary_metric']) { [string]$standard.primary_metric } else { 'senescent_ratio' }
$primaryUnit = if ($standard.PSObject.Properties['primary_unit']) { [string]$standard.primary_unit } else { 'area_ratio' }
$direction = if ($standard.PSObject.Properties['direction']) { [string]$standard.direction } else { 'lower_is_better' }
$autoGrade = if ($standard.PSObject.Properties['auto_grade']) { [bool]$standard.auto_grade } else { $true }
$thresholdStatus = if ($standard.PSObject.Properties['threshold_status']) { [string]$standard.threshold_status } else { 'draft_requires_expert_confirmation' }
$requiredObservationFields = @()
if ($standard.PSObject.Properties['required_observation_fields']) {
    $requiredObservationFields = @($standard.required_observation_fields | ForEach-Object { [string]$_ })
}

if ($stressType -notin @('drought','cold','flood')) { throw "Unsupported stress_type '$stressType'." }
if ($primaryMetric -notin @('senescent_ratio','green_ratio','survival_rate')) { throw "Unsupported primary_metric '$primaryMetric'." }
if ($stressType -eq 'flood' -and $primaryMetric -ne 'survival_rate') { throw 'Flood standard must use primary_metric=survival_rate.' }
if ($stressType -ne 'flood' -and $primaryMetric -eq 'survival_rate') { throw 'survival_rate is currently valid only for flood.' }

# Validate identities and original-pixel crops before creating analysis artifacts.
# Missing phases/CK remain explicit warnings so partial experiments can run.
$manifestValidator = Join-Path $scriptRoot 'validate-manifest.py'
$ValidationPython = Resolve-RicePython -PythonPath $ValidationPython
if (-not (Test-Path -LiteralPath $manifestValidator -PathType Leaf)) { throw "Manifest validator not found: $manifestValidator" }
$validationText = & $ValidationPython -B $manifestValidator --manifest $manifestFull --stress-type $stressType
$validationExitCode = $LASTEXITCODE
try { $manifestValidation = ($validationText -join [Environment]::NewLine) | ConvertFrom-Json }
catch { throw "Manifest validation did not return JSON. Check Python/Pillow runtime. $validationText" }
if ($validationExitCode -ne 0 -or -not $manifestValidation.valid) {
    $validationErrors = @($manifestValidation.errors | ForEach-Object { $_.code + ': ' + $_.message }) -join [Environment]::NewLine
    throw "Manifest validation failed before analysis:`n$validationErrors"
}
foreach ($warning in @($manifestValidation.warnings)) { Write-Warning ($warning.code + ': ' + $warning.message) }

if (-not $OutputDir) { $OutputDir = Join-Path $manifestDir 'rice-stress-output' }
$outputRoot = [System.IO.Path]::GetFullPath($OutputDir)
$measurementDir = Join-Path $outputRoot 'measurements'
$maskDir = Join-Path $outputRoot 'masks'
New-Item -ItemType Directory -Path $measurementDir,$maskDir -Force | Out-Null
$manifestValidation | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath (Join-Path $outputRoot 'manifest_validation.json') -Encoding UTF8

function Resolve-InputPath {
    param([string]$Path, [string]$BaseDirectory)
    if ([System.IO.Path]::IsPathRooted($Path)) { return [System.IO.Path]::GetFullPath($Path) }
    return [System.IO.Path]::GetFullPath((Join-Path $BaseDirectory $Path))
}

function Get-Number {
    param([object]$Row, [string]$Name, [double]$Default = 0.0)
    if ($null -eq $Row) { return $Default }
    $property = $Row.PSObject.Properties[$Name]
    if ($null -eq $property -or [string]::IsNullOrWhiteSpace([string]$property.Value)) { return $Default }
    return [double]$property.Value
}

function Find-GradeRule {
    param([object]$Standard, [double]$Value)
    foreach ($candidate in @($Standard.grades)) {
        $minimum = if ($candidate.PSObject.Properties['value_min']) { [double]$candidate.value_min } elseif ($candidate.PSObject.Properties['dead_ratio_min']) { [double]$candidate.dead_ratio_min } else { 0.0 }
        $maximum = if ($candidate.PSObject.Properties['value_max']) { [double]$candidate.value_max } elseif ($candidate.PSObject.Properties['dead_ratio_max']) { [double]$candidate.dead_ratio_max } else { 1.0 }
        $maxInclusive = if ($candidate.PSObject.Properties['value_max_inclusive']) { [bool]$candidate.value_max_inclusive } else { $false }
        $minOk = $Value -ge $minimum
        $maxOk = if ($maxInclusive) { $Value -le $maximum } else { $Value -lt $maximum }
        if ($minOk -and $maxOk) { return $candidate }
    }
    return $null
}

function Get-BoundaryDistance {
    param([object]$Rule, [double]$Value)
    if ($null -eq $Rule) { return 0.0 }
    $distances = New-Object System.Collections.Generic.List[double]
    if ($Rule.PSObject.Properties['value_min']) { $distances.Add([Math]::Abs($Value - [double]$Rule.value_min)) }
    if ($Rule.PSObject.Properties['value_max']) { $distances.Add([Math]::Abs($Value - [double]$Rule.value_max)) }
    if ($Rule.PSObject.Properties['dead_ratio_min']) { $distances.Add([Math]::Abs($Value - [double]$Rule.dead_ratio_min)) }
    if ($Rule.PSObject.Properties['dead_ratio_max']) { $distances.Add([Math]::Abs($Value - [double]$Rule.dead_ratio_max)) }
    if ($distances.Count -eq 0) { return 1.0 }
    return ($distances | Measure-Object -Minimum).Minimum
}

$observations = @{}
if ($ObservationsCsv) {
    if (-not (Test-Path -LiteralPath $ObservationsCsv -PathType Leaf)) { throw "Observations CSV not found: $ObservationsCsv" }
    foreach ($row in Import-Csv -LiteralPath (Resolve-Path -LiteralPath $ObservationsCsv).Path -Encoding UTF8) {
        if ($row.sample_id) { $observations[[string]$row.sample_id] = $row }
    }
}

$sampleRows = New-Object System.Collections.Generic.List[object]
$supplementaryRows = New-Object System.Collections.Generic.List[object]
$manifestRows = @(Import-Csv -LiteralPath $manifestFull -Encoding UTF8)
$seenSampleIds = @{}

foreach ($manifestRow in $manifestRows) {
    if ([string]::IsNullOrWhiteSpace([string]$manifestRow.sample_id)) { throw 'Manifest row is missing required sample_id.' }
    if ([string]::IsNullOrWhiteSpace([string]$manifestRow.image_path)) { throw "Manifest row '$($manifestRow.sample_id)' is missing required image_path." }

    $sampleId = [string]$manifestRow.sample_id
    if ($seenSampleIds.ContainsKey($sampleId)) { throw "Duplicate sample_id in manifest: $sampleId" }
    $seenSampleIds[$sampleId] = $true
    $viewAngle = if ($manifestRow.PSObject.Properties['view_angle'] -and -not [string]::IsNullOrWhiteSpace([string]$manifestRow.view_angle)) { ([string]$manifestRow.view_angle).Trim().ToLowerInvariant() } else { 'front' }

    $imagePath = Resolve-InputPath -Path ([string]$manifestRow.image_path) -BaseDirectory $manifestDir
    if (-not (Test-Path -LiteralPath $imagePath -PathType Leaf)) { throw "Sample image not found for '$sampleId': $imagePath" }

    $excludeBottom = Get-Number -Row $manifestRow -Name 'exclude_bottom_percent' -Default 0.0
    $cropX = [int](Get-Number -Row $manifestRow -Name 'crop_x' -Default 0)
    $cropY = [int](Get-Number -Row $manifestRow -Name 'crop_y' -Default 0)
    $cropWidth = [int](Get-Number -Row $manifestRow -Name 'crop_width' -Default 0)
    $cropHeight = [int](Get-Number -Row $manifestRow -Name 'crop_height' -Default 0)

    $measurementJson = Join-Path $measurementDir ("$sampleId.metrics.json")
    $maskPath = Join-Path $maskDir ("$sampleId.mask.png")

    $sampleEngine = $AnalysisEngine
    if ($manifestRow.PSObject.Properties['analysis_engine'] -and -not [string]::IsNullOrWhiteSpace([string]$manifestRow.analysis_engine)) { $sampleEngine = ([string]$manifestRow.analysis_engine).ToLowerInvariant() }
    if ($sampleEngine -notin @('builtin','plantcv','imagej')) { throw "Unsupported analysis_engine '$sampleEngine' for sample '$sampleId'." }

    switch ($sampleEngine) {
        'builtin' { $analysisJson = & $analyzer -ImagePath $imagePath -OutputJson $measurementJson -MaskPath $maskPath -MaxWidth $MaxWidth -ExcludeBottomPercent $excludeBottom -NeighborRadius $NeighborRadius -CropX $cropX -CropY $cropY -CropWidth $cropWidth -CropHeight $cropHeight }
        'plantcv' { $analysisJson = & $plantcvRunner -ImagePath $imagePath -SampleId $sampleId -OutputJson $measurementJson -MaskPath $maskPath -PythonPath $PlantCvPython -AgriVisionHome $AgriVisionHome -MaxWidth $MaxWidth -ExcludeBottomPercent $excludeBottom -CropX $cropX -CropY $cropY -CropWidth $cropWidth -CropHeight $cropHeight }
        'imagej' { $analysisJson = & $imagejRunner -ImagePath $imagePath -SampleId $sampleId -OutputJson $measurementJson -MaskPath $maskPath -ImageJPath $ImageJPath -AgriVisionHome $AgriVisionHome -MaxWidth $ImageJMaxWidth -ExcludeBottomPercent $excludeBottom -CropX $cropX -CropY $cropY -CropWidth $cropWidth -CropHeight $cropHeight; $maskPath = '' }
    }

    $analysis = $analysisJson | ConvertFrom-Json
    if ($analysis.PSObject.Properties['analysis']) { $deadRatio = [double]$analysis.analysis.senescent_ratio; $greenRatio = [double]$analysis.analysis.green_ratio } else { $deadRatio = [double]$analysis.senescent_ratio; $greenRatio = [double]$analysis.green_ratio }
    $toolSource = if ($analysis.PSObject.Properties['tool']) { [string]$analysis.tool } else { 'rice-abiotic-stress-image-analyzer' }
    if ($analysis.PSObject.Properties['artifacts'] -and $analysis.artifacts.PSObject.Properties['mask']) { $maskPath = [string]$analysis.artifacts.mask }
    if ($manifestRow.PSObject.Properties['measurement_json'] -and -not [string]::IsNullOrWhiteSpace([string]$manifestRow.measurement_json)) {
        $externalPath = Resolve-InputPath -Path ([string]$manifestRow.measurement_json) -BaseDirectory $manifestDir
        if (-not (Test-Path -LiteralPath $externalPath -PathType Leaf)) { throw "External measurement JSON not found for '$sampleId': $externalPath" }
        $external = Get-Content -LiteralPath $externalPath -Raw -Encoding UTF8 | ConvertFrom-Json
        if ($external.PSObject.Properties['senescent_ratio']) { $deadRatio = [double]$external.senescent_ratio }
        if ($external.PSObject.Properties['green_ratio']) { $greenRatio = [double]$external.green_ratio }
        $toolSource = if ($external.PSObject.Properties['tool']) { [string]$external.tool } else { 'external-json' }
    }

    # Top-view colour ratios are supporting observations, never another pot or
    # a substitute primary endpoint. In particular, no flood plant counts or
    # manual grades are requested/inherited for this secondary photograph.
    if ($viewAngle -eq 'top') {
        $supplementaryRows.Add([pscustomobject][ordered]@{
            stress_type = $stressType
            batch_id = [string]$manifestRow.batch_id
            sample_id = $sampleId
            plot_id = [string]$manifestRow.plot_id
            treatment_name = [string]$manifestRow.treatment_name
            is_ck = [int]$manifestRow.is_ck
            pot_id = [string]$manifestRow.pot_id
            timepoint = [string]$manifestRow.timepoint
            view_angle = 'top'
            analysis_role = 'supplementary'
            primary_metric = ''
            primary_value = $null
            green_ratio = [Math]::Round($greenRatio, 6)
            senescent_ratio = [Math]::Round($deadRatio, 6)
            grade = $null
            manual_grade = $null
            expert_grade = $null
            needs_review = $true
            review_reason = 'supplementary_view_only; mask_review_required'
            image_path = $imagePath
            tool_source = $toolSource
            metrics_json = $measurementJson
            mask_path = $maskPath
        })
        continue
    }

    $observation = if ($observations.ContainsKey($sampleId)) { $observations[$sampleId] } else { $null }
    $rollingScore = Get-Number -Row $observation -Name 'rolling_score' -Default 0.0
    $wiltingScore = Get-Number -Row $observation -Name 'wilting_score' -Default 0.0
    $leafTipScore = Get-Number -Row $observation -Name 'leaf_tip_score' -Default 0.0
    $deadLeafRatio = Get-Number -Row $observation -Name 'dead_leaf_ratio' -Default 0.0
    $newLeafScore = Get-Number -Row $observation -Name 'new_leaf_score' -Default 0.0
    $stemGreenScore = Get-Number -Row $observation -Name 'stem_green_score' -Default 0.0
    $manualGrade = Get-Number -Row $observation -Name 'manual_grade' -Default 0.0
    $expertGrade = Get-Number -Row $observation -Name 'expert_grade' -Default 0.0
    $notes = if ($observation -and $observation.notes) { [string]$observation.notes } else { '' }
    $reviewDecision = if ($observation -and $observation.PSObject.Properties['review_decision']) { [string]$observation.review_decision } else { '' }

    $plantTotal = $null
    $plantAlive = $null
    $survivalRate = $null
    $observationComplete = $true
    $reviewReasons = New-Object System.Collections.Generic.List[string]

    if ($observation) {
        if ($observation.PSObject.Properties['plant_count_total'] -and -not [string]::IsNullOrWhiteSpace([string]$observation.plant_count_total)) { $plantTotal = [double]$observation.plant_count_total }
        if ($observation.PSObject.Properties['plant_count_alive'] -and -not [string]::IsNullOrWhiteSpace([string]$observation.plant_count_alive)) { $plantAlive = [double]$observation.plant_count_alive }
        if ($observation.PSObject.Properties['survival_rate'] -and -not [string]::IsNullOrWhiteSpace([string]$observation.survival_rate)) { $survivalRate = [double]$observation.survival_rate }
    }
    if ($null -ne $plantTotal -and $null -ne $plantAlive -and $plantTotal -gt 0 -and $plantAlive -ge 0 -and $plantAlive -le $plantTotal) { $survivalRate = $plantAlive / $plantTotal } elseif ($stressType -eq 'flood' -and $null -eq $survivalRate) { $observationComplete = $false }

    foreach ($field in $requiredObservationFields) {
        if ($null -eq $observation -or -not $observation.PSObject.Properties[$field] -or [string]::IsNullOrWhiteSpace([string]$observation.PSObject.Properties[$field].Value)) { $observationComplete = $false; $reviewReasons.Add("missing_observation:$field") }
    }

    $primaryValue = switch ($primaryMetric) {
        'senescent_ratio' { [double]$deadRatio }
        'green_ratio' { [double]$greenRatio }
        'survival_rate' { if ($null -ne $survivalRate) { [double]$survivalRate } else { $null } }
    }

    $grade = $null
    $label = ''
    $confidence = 0.90
    $rule = $null
    if ($autoGrade -and $null -ne $primaryValue) {
        $rule = Find-GradeRule -Standard $standard -Value ([double]$primaryValue)
        if ($null -eq $rule) { $label = 'no_matching_grade_rule'; $confidence = 0.30; $reviewReasons.Add('no_matching_grade_rule') }
        else {
            $grade = [double]$rule.grade
            $label = [string]$rule.label
            if ([double]$primaryValue -gt 0.0 -and [double]$primaryValue -lt 1.0) {
                $boundaryDistance = Get-BoundaryDistance -Rule $rule -Value ([double]$primaryValue)
                if ($boundaryDistance -lt 0.03) { $confidence -= 0.20; $reviewReasons.Add('grade_boundary') } elseif ($boundaryDistance -lt 0.07) { $confidence -= 0.10 }
            }
        }
    } elseif (-not $autoGrade) { $label = 'manual_grade_required'; $confidence = 0.30; $reviewReasons.Add('automatic_grading_disabled') }
    else { $label = 'primary_metric_unavailable'; $confidence = 0.30; $reviewReasons.Add('primary_metric_unavailable') }

    if (-not $observationComplete) { $confidence = [Math]::Min($confidence, 0.40); $reviewReasons.Add('observation_incomplete') }
    $rollingMax = if ($rule -and $rule.PSObject.Properties['rolling_max']) { [double]$rule.rolling_max } else { 3.0 }
    $wiltingMax = if ($rule -and $rule.PSObject.Properties['wilting_max']) { [double]$rule.wilting_max } else { 3.0 }
    if ($rollingScore -gt $rollingMax -or $wiltingScore -gt $wiltingMax) { $confidence -= 0.10; $reviewReasons.Add('manual_score_exceeds_rule') }
    if ($manualGrade -gt 0) {
        $grade = $manualGrade
        $manualRule = @($standard.grades) | Where-Object { [double]$_.grade -eq $manualGrade } | Select-Object -First 1
        $label = if ($manualRule) { [string]$manualRule.label } else { 'manual' }
        $confidence = 1.0
        $reviewReasons.Remove('automatic_grading_disabled') | Out-Null
        $reviewReasons.Remove('primary_metric_unavailable') | Out-Null
    }

    $confidence = [Math]::Max(0.30, [Math]::Min(0.95, $confidence))
    $needsReview = ($reviewReasons.Count -gt 0) -or ($confidence -lt $ReviewConfidence)
    $reviewReasonText = if ($reviewReasons.Count -gt 0) { ($reviewReasons | Select-Object -Unique) -join '; ' } else { '' }

    $plotId = if ($manifestRow.plot_id) { [string]$manifestRow.plot_id } else { 'ALL' }
    $replicate = if ($manifestRow.PSObject.Properties['replicate'] -and $manifestRow.replicate) { [string]$manifestRow.replicate } else { '' }
    $batchId = if ($manifestRow.PSObject.Properties['batch_id'] -and $manifestRow.batch_id) { [string]$manifestRow.batch_id } else { '' }
    $potId = if ($manifestRow.PSObject.Properties['pot_id'] -and $manifestRow.pot_id) { [string]$manifestRow.pot_id } else { $sampleId }
    $timepoint = if ($manifestRow.PSObject.Properties['timepoint'] -and $manifestRow.timepoint) { [string]$manifestRow.timepoint } else { '' }
    $manifestStressType = if ($manifestRow.PSObject.Properties['stress_type'] -and $manifestRow.stress_type) { [string]$manifestRow.stress_type } else { $stressType }
    if ($manifestStressType -ne $stressType) { $reviewReasons.Add("manifest_stress_type_mismatch:$manifestStressType"); $needsReview = $true; $reviewReasonText = ($reviewReasons | Select-Object -Unique) -join '; ' }

    $sampleRows.Add([pscustomobject][ordered]@{
        stress_type = $stressType
        batch_id = $batchId
        sample_id = $sampleId
        plot_id = $plotId
        treatment_name = if ($manifestRow.PSObject.Properties['treatment_name']) { [string]$manifestRow.treatment_name } else { '' }
        is_ck = if ($manifestRow.PSObject.Properties['is_ck']) { [int](Get-Number -Row $manifestRow -Name 'is_ck' -Default 0) } else { 0 }
        pot_id = $potId
        timepoint = $timepoint
        view_angle = 'front'
        analysis_role = 'primary'
        replicate = $replicate
        primary_metric = $primaryMetric
        primary_unit = $primaryUnit
        primary_value = if ($null -ne $primaryValue) { [Math]::Round([double]$primaryValue, 6) } else { $null }
        survival_rate = if ($null -ne $survivalRate) { [Math]::Round([double]$survivalRate, 6) } else { $null }
        plant_count_total = $plantTotal
        plant_count_alive = $plantAlive
        observation_complete = $observationComplete
        image_path = $imagePath
        tool_source = $toolSource
        green_ratio = [Math]::Round($greenRatio, 6)
        senescent_ratio = [Math]::Round($deadRatio, 6)
        rolling_score = $rollingScore
        wilting_score = $wiltingScore
        leaf_tip_score = $leafTipScore
        dead_leaf_ratio = $deadLeafRatio
        new_leaf_score = $newLeafScore
        stem_green_score = $stemGreenScore
        manual_grade = $manualGrade
        expert_grade = $expertGrade
        review_decision = $reviewDecision
        grade = if ($null -ne $grade) { [double]$grade } else { $null }
        grade_label = $label
        confidence = [Math]::Round($confidence, 4)
        needs_review = $needsReview
        review_reason = $reviewReasonText
        notes = $notes
        metrics_json = $measurementJson
        mask_path = $maskPath
    })
}

$sampleCsv = Join-Path $outputRoot 'sample_grades.csv'
$sampleRows | Export-Csv -LiteralPath $sampleCsv -NoTypeInformation -Encoding UTF8
$supplementaryCsv = Join-Path $outputRoot 'supplementary_view_metrics.csv'
if ($supplementaryRows.Count -gt 0) {
    $supplementaryRows | Export-Csv -LiteralPath $supplementaryCsv -NoTypeInformation -Encoding UTF8
} else {
    # Keep a readable header even when no optional top photographs were supplied.
    '"stress_type","batch_id","sample_id","plot_id","treatment_name","is_ck","pot_id","timepoint","view_angle","analysis_role","primary_metric","primary_value","green_ratio","senescent_ratio","grade","manual_grade","expert_grade","needs_review","review_reason","image_path","tool_source","metrics_json","mask_path"' | Set-Content -LiteralPath $supplementaryCsv -Encoding UTF8
}
$viewCoverageCsv = Join-Path $outputRoot 'view_coverage.csv'
@($manifestValidation.view_coverage) | Export-Csv -LiteralPath $viewCoverageCsv -NoTypeInformation -Encoding UTF8

$plotRows = New-Object System.Collections.Generic.List[object]
foreach ($group in ($sampleRows | Group-Object -Property batch_id, plot_id, timepoint)) {
    $rows = @($group.Group)
    $first = $rows[0]
    $validGradeRows = @($rows | Where-Object { $null -ne $_.grade -and [string]$_.grade -ne '' })
    $averageGrade = if ($validGradeRows.Count -gt 0) { ($validGradeRows | Measure-Object -Property grade -Average).Average } else { $null }
    $count = $rows.Count
    $gradeTotal = if ($validGradeRows.Count -gt 0) { ($validGradeRows | Measure-Object -Property grade -Sum).Sum } else { $null }
    $stressIndex = if ($standard.grade_max -and $validGradeRows.Count -gt 0) { ($gradeTotal / ($validGradeRows.Count * [double]$standard.grade_max)) * 100.0 } else { $null }
    $validPrimaryRows = @($rows | Where-Object { $null -ne $_.primary_value -and [string]$_.primary_value -ne '' })
    $averagePrimary = if ($validPrimaryRows.Count -gt 0) { ($validPrimaryRows | Measure-Object -Property primary_value -Average).Average } else { $null }
    $distribution = @{}
    foreach ($gradeValue in ($validGradeRows | Select-Object -ExpandProperty grade -Unique | Sort-Object)) { $distribution[[string]$gradeValue] = @($validGradeRows | Where-Object { $_.grade -eq $gradeValue }).Count }
    $plotRows.Add([pscustomobject][ordered]@{
        stress_type = $stressType
        batch_id = $first.batch_id
        plot_id = $first.plot_id
        timepoint = $first.timepoint
        sample_count = $count
        biological_pot_count = @($rows | ForEach-Object { $_.batch_id + [char]31 + $_.pot_id } | Sort-Object -Unique).Count
        valid_grade_count = $validGradeRows.Count
        average_grade = if ($null -ne $averageGrade) { [Math]::Round([double]$averageGrade, 4) } else { $null }
        average_primary_value = if ($null -ne $averagePrimary) { [Math]::Round([double]$averagePrimary, 6) } else { $null }
        stress_index = if ($null -ne $stressIndex) { [Math]::Round($stressIndex, 2) } else { $null }
        drought_index = if ($stressType -eq 'drought' -and $null -ne $stressIndex) { [Math]::Round($stressIndex, 2) } else { $null }
        grade_1 = if ($distribution.ContainsKey('1')) { $distribution['1'] } else { 0 }
        grade_3 = if ($distribution.ContainsKey('3')) { $distribution['3'] } else { 0 }
        grade_5 = if ($distribution.ContainsKey('5')) { $distribution['5'] } else { 0 }
        grade_7 = if ($distribution.ContainsKey('7')) { $distribution['7'] } else { 0 }
        grade_9 = if ($distribution.ContainsKey('9')) { $distribution['9'] } else { 0 }
        review_count = @($rows | Where-Object { $_.needs_review }).Count
    })
}

$plotCsv = Join-Path $outputRoot 'plot_summary.csv'
$plotRows | Export-Csv -LiteralPath $plotCsv -NoTypeInformation -Encoding UTF8

$result = [pscustomobject][ordered]@{
    schema_version = '2.2'
    generated_at = (Get-Date).ToString('o')
    stress_type = $stressType
    standard_id = [string]$standard.standard_id
    standard_name = [string]$standard.name
    primary_metric = $primaryMetric
    primary_unit = $primaryUnit
    direction = $direction
    auto_grade = $autoGrade
    threshold_status = $thresholdStatus
    manifest_validation = $manifestValidation
    sample_count = $sampleRows.Count
    primary_sample_count = $sampleRows.Count
    supplementary_sample_count = $supplementaryRows.Count
    image_observation_count = $manifestRows.Count
    biological_pot_count = @($sampleRows | ForEach-Object { $_.batch_id + [char]31 + $_.pot_id } | Sort-Object -Unique).Count
    sample_csv = $sampleCsv
    supplementary_view_csv = $supplementaryCsv
    view_coverage_csv = $viewCoverageCsv
    plot_csv = $plotCsv
    samples = $sampleRows
    supplementary_samples = $supplementaryRows
    view_policy = 'front_required_top_optional; primary_statistics_use_front_only'
    plots = $plotRows
}

$resultJson = Join-Path $outputRoot 'survey_result.json'
$result | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath $resultJson -Encoding UTF8
$result | ConvertTo-Json -Depth 10 -Compress
