[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$ImagePath,

    [Parameter(Mandatory = $true)]
    [string]$SampleId,

    [string]$OutputJson,

    [string]$MaskPath,

    [string]$PythonPath,

    [string]$AgriVisionHome = $env:AGRIVISION_HOME,

    [int]$MaxWidth = 900,

    [ValidateRange(0.0, 0.45)]
    [double]$ExcludeBottomPercent = 0.0,

    [int]$CropX = 0,
    [int]$CropY = 0,
    [int]$CropWidth = 0,
    [int]$CropHeight = 0
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$scriptRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
. (Join-Path $scriptRoot 'resolve-python.ps1')
$pythonScript = Join-Path $scriptRoot 'plantcv_rice_stress.py'

if (-not $PythonPath -and $AgriVisionHome) {
    $PythonPath = Join-Path $AgriVisionHome 'Python311\python.exe'
}
$PythonPath = Resolve-RicePython -PythonPath $PythonPath -Probe 'import cv2, numpy; from plantcv import plantcv' -Dependencies 'OpenCV, NumPy and PlantCV'
if (-not (Test-Path -LiteralPath $pythonScript -PathType Leaf)) {
    throw "PlantCV helper not found: $pythonScript"
}
if (-not (Test-Path -LiteralPath $ImagePath -PathType Leaf)) {
    throw "Image not found: $ImagePath"
}

if (-not $OutputJson) {
    $OutputJson = [System.IO.Path]::ChangeExtension($ImagePath, '.plantcv.json')
}
if (-not $MaskPath) {
    $MaskPath = [System.IO.Path]::ChangeExtension($ImagePath, '.plantcv.mask.png')
}

$OutputJson = [System.IO.Path]::GetFullPath($OutputJson)
$MaskPath = [System.IO.Path]::GetFullPath($MaskPath)
New-Item -ItemType Directory -Path (Split-Path -Parent $OutputJson) -Force | Out-Null
New-Item -ItemType Directory -Path (Split-Path -Parent $MaskPath) -Force | Out-Null

$args = @(
    $pythonScript,
    '--image', (Resolve-Path -LiteralPath $ImagePath).Path,
    '--output', $OutputJson,
    '--mask', $MaskPath,
    '--sample-id', $SampleId,
    '--max-width', $MaxWidth,
    '--exclude-bottom-percent', $ExcludeBottomPercent,
    '--crop-x', $CropX,
    '--crop-y', $CropY,
    '--crop-width', $CropWidth,
    '--crop-height', $CropHeight
)

$result = & $PythonPath -B @args 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "PlantCV analysis failed: $($result -join [Environment]::NewLine)"
}

if (-not (Test-Path -LiteralPath $OutputJson -PathType Leaf)) {
    throw "PlantCV did not create output JSON: $OutputJson"
}

return (Get-Content -LiteralPath $OutputJson -Raw -Encoding UTF8)
