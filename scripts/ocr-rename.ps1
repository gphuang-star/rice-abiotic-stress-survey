[CmdletBinding()]
param(
    [string]$InputRoot = '',
    [Parameter(Mandatory = $true)][string]$OutputDir,
    [string]$BatchId = '',
    [ValidateSet('drought','cold','flood')][string]$StressType = 'cold',
    [string]$Aliases = '',
    [string]$HandwrittenMap = '',
    [string]$ApplyPlan = '',
    [string]$AutoRiceRoot = $env:RICE_AUTO_RICE_ROOT,
    [double]$MinScore = 0.25,
    [int]$MaxWidth = 2400,
    [string]$Roi = '',
    [ValidateSet('front','top')][string]$ViewAngle = '',
    [switch]$Apply,
    [ValidateSet('copy','move')][string]$Mode = 'copy',
    [string]$NamingTemplate = '{batch_id}_{stress_type}_{plot_id}_{phase}_{view_angle}_{sequence:04d}{ext}',
    [string]$PythonPath,
    [string]$ModelRoot = $env:RICE_OCR_MODEL_ROOT
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

if ($Apply -and -not $ApplyPlan) { throw 'Bare -Apply is disabled. Review the CSV and pass -ApplyPlan instead.' }
if (-not $ApplyPlan -and -not $InputRoot) { throw '-InputRoot is required to generate a preview.' }
if ($Mode -ne 'copy') { throw 'This pilot supports copy only; move is disabled to preserve originals.' }

$scriptRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
. (Join-Path $scriptRoot 'resolve-python.ps1')
if (-not $PythonPath -and $AutoRiceRoot) {
    $legacyPython = Join-Path $AutoRiceRoot 'Python\python.exe'
    if (Test-Path -LiteralPath $legacyPython -PathType Leaf) { $PythonPath = $legacyPython }
}
$python = Resolve-RicePython -PythonPath $PythonPath
$script = Join-Path $scriptRoot 'ocr-rename.py'
if (-not (Test-Path -LiteralPath $script -PathType Leaf)) { throw "Rename script not found: $script" }
if (-not $Aliases) { $Aliases = Join-Path (Split-Path -Parent $scriptRoot) 'assets\label-aliases.csv' }

$argsList = @(
    '-B',
    $script,
    '--output-dir', $OutputDir,
    '--stress-type', $StressType,
    '--aliases', $Aliases,
    '--min-score', $MinScore.ToString([System.Globalization.CultureInfo]::InvariantCulture),
    '--max-width', $MaxWidth.ToString([System.Globalization.CultureInfo]::InvariantCulture),
    '--mode', $Mode,
    '--naming-template', $NamingTemplate
)
if ($AutoRiceRoot) { $argsList += @('--autoric-root', $AutoRiceRoot) }
if ($ModelRoot) { $argsList += @('--model-root', $ModelRoot) }
if ($InputRoot) { $argsList += @('--input-root', $InputRoot) }
if ($HandwrittenMap) { $argsList += @('--handwritten-map', $HandwrittenMap) }
if ($ApplyPlan) { $argsList += @('--apply-plan', $ApplyPlan) }
if ($BatchId) { $argsList += @('--batch-id', $BatchId) }
if ($Roi) { $argsList += @('--roi', $Roi) }
if ($ViewAngle) { $argsList += @('--view-angle', $ViewAngle) }
if ($Apply) { $argsList += '--apply' }

& $python @argsList
exit $LASTEXITCODE
