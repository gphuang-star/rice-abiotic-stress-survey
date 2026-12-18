[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$StandardPath
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

if (-not (Test-Path -LiteralPath $StandardPath -PathType Leaf)) { throw "Standard not found: $StandardPath" }
$standard = Get-Content -LiteralPath (Resolve-Path -LiteralPath $StandardPath).Path -Raw -Encoding UTF8 | ConvertFrom-Json
$errors = New-Object System.Collections.Generic.List[string]
$warnings = New-Object System.Collections.Generic.List[string]

$required = @('schema_version','standard_id','stress_type','primary_metric','primary_unit','direction','grade_max','threshold_status')
foreach ($name in $required) {
    if (-not $standard.PSObject.Properties[$name] -or [string]::IsNullOrWhiteSpace([string]$standard.PSObject.Properties[$name].Value)) { $errors.Add("missing_required_field:$name") }
}

$stressType = if ($standard.PSObject.Properties['stress_type']) { [string]$standard.stress_type } else { '' }
$primaryMetric = if ($standard.PSObject.Properties['primary_metric']) { [string]$standard.primary_metric } else { '' }
$autoGrade = if ($standard.PSObject.Properties['auto_grade']) { [bool]$standard.auto_grade } else { $true }
$thresholdStatus = if ($standard.PSObject.Properties['threshold_status']) { [string]$standard.threshold_status } else { '' }

if ($stressType -notin @('drought','cold','flood')) { $errors.Add("unsupported_stress_type:$stressType") }
if ($primaryMetric -notin @('senescent_ratio','green_ratio','survival_rate')) { $errors.Add("unsupported_primary_metric:$primaryMetric") }
if ($stressType -eq 'flood' -and $primaryMetric -ne 'survival_rate') { $errors.Add('flood_requires_survival_rate') }
if ($stressType -ne 'flood' -and $primaryMetric -eq 'survival_rate') { $errors.Add('survival_rate_only_for_flood') }

if ($stressType -eq 'flood') {
    $requiredObs = @()
    if ($standard.PSObject.Properties['required_observation_fields']) { $requiredObs = @($standard.required_observation_fields | ForEach-Object { [string]$_ }) }
    foreach ($field in @('plant_count_total','plant_count_alive')) {
        if ($field -notin $requiredObs) { $errors.Add("flood_missing_required_observation:$field") }
    }
}

$grades = @()
if ($standard.PSObject.Properties['grades']) { $grades = @($standard.grades) }
if ($autoGrade -and $grades.Count -eq 0) { $errors.Add('auto_grade_requires_grades') }
if (-not $autoGrade -and $grades.Count -gt 0) { $warnings.Add('grades_present_but_auto_grade_is_false') }
$seenGrades = @{}
foreach ($rule in $grades) {
    if (-not $rule.PSObject.Properties['grade']) { $errors.Add('grade_rule_missing_grade'); continue }
    $gradeKey = [string]$rule.grade
    if ($seenGrades.ContainsKey($gradeKey)) { $errors.Add("duplicate_grade:$gradeKey") }
    $seenGrades[$gradeKey] = $true
    $hasRange = ($rule.PSObject.Properties['value_min'] -and $rule.PSObject.Properties['value_max']) -or ($rule.PSObject.Properties['dead_ratio_min'] -and $rule.PSObject.Properties['dead_ratio_max'])
    if (-not $hasRange) { $errors.Add("grade_rule_missing_range:$gradeKey") }
}

if ($thresholdStatus -eq 'draft_requires_expert_confirmation') { $warnings.Add('thresholds_are_draft_and_require_expert_confirmation') }
$result = [pscustomobject][ordered]@{
    standard_path = (Resolve-Path -LiteralPath $StandardPath).Path
    standard_id = if ($standard.PSObject.Properties['standard_id']) { [string]$standard.standard_id } else { '' }
    stress_type = $stressType
    primary_metric = $primaryMetric
    auto_grade = $autoGrade
    threshold_status = $thresholdStatus
    status = if ($errors.Count -eq 0) { 'PASS' } else { 'FAIL' }
    errors = @($errors)
    warnings = @($warnings)
}
$result | ConvertTo-Json -Depth 5
if ($errors.Count -gt 0) { exit 2 }
