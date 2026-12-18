[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$ImagePath,

    [Parameter(Mandatory = $true)]
    [string]$SampleId,

    [string]$OutputJson,

    [string]$ImageJPath,

    [string]$AgriVisionHome = $env:AGRIVISION_HOME,

    [int]$MaxWidth = 600,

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
$templatePath = Join-Path $scriptRoot 'imagej\rice_stress_measure.ijm'

if (-not $ImageJPath -and $AgriVisionHome) {
    foreach ($relativePath in @('ImageJ\ImageJ\ImageJ.exe', 'ImageJ\ImageJ-win64.exe', 'Fiji.app\ImageJ-win64.exe', 'Fiji.app\fiji.exe')) {
        $candidate = Join-Path $AgriVisionHome $relativePath
        if (Test-Path -LiteralPath $candidate -PathType Leaf) { $ImageJPath = $candidate; break }
    }
}
if (-not $ImageJPath) {
    $command = Get-Command -Name 'ImageJ-win64.exe','fiji.exe','ImageJ.exe' -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($command) { $ImageJPath = $command.Source }
}
if (-not $ImageJPath -or -not (Test-Path -LiteralPath $ImageJPath -PathType Leaf)) {
    throw 'ImageJ/Fiji was not found. Pass -ImageJPath with the executable path or configure AGRIVISION_HOME.'
}
if (-not (Test-Path -LiteralPath $templatePath -PathType Leaf)) {
    throw "ImageJ macro template not found: $templatePath"
}
if (-not (Test-Path -LiteralPath $ImagePath -PathType Leaf)) {
    throw "Image not found: $ImagePath"
}

if (-not $OutputJson) {
    $OutputJson = [System.IO.Path]::ChangeExtension($ImagePath, '.imagej.json')
}
$OutputJson = [System.IO.Path]::GetFullPath($OutputJson)
$outputDirectory = Split-Path -Parent $OutputJson
New-Item -ItemType Directory -Path $outputDirectory -Force | Out-Null

function Convert-ToMacroPath {
    param([string]$Path)
    return ([System.IO.Path]::GetFullPath($Path)).Replace('\','/')
}

$macro = Get-Content -LiteralPath $templatePath -Raw -Encoding UTF8
$macro = $macro.Replace('{{INPUT}}', (Convert-ToMacroPath (Resolve-Path -LiteralPath $ImagePath).Path))
$macro = $macro.Replace('{{OUTPUT}}', (Convert-ToMacroPath $OutputJson))
$macro = $macro.Replace('{{SAMPLE_ID}}', ($SampleId.Replace('"','\"')))
$macro = $macro.Replace('{{MAX_WIDTH}}', [string]$MaxWidth)
$macro = $macro.Replace('{{EXCLUDE_BOTTOM}}', [string]$ExcludeBottomPercent)
$macro = $macro.Replace('{{CROP_X}}', [string]$CropX)
$macro = $macro.Replace('{{CROP_Y}}', [string]$CropY)
$macro = $macro.Replace('{{CROP_WIDTH}}', [string]$CropWidth)
$macro = $macro.Replace('{{CROP_HEIGHT}}', [string]$CropHeight)

$generatedMacro = Join-Path $outputDirectory ("$SampleId.imagej-macro.ijm")
[System.IO.File]::WriteAllText($generatedMacro, $macro, [System.Text.UTF8Encoding]::new($false))
$macroArg = (Convert-ToMacroPath $generatedMacro)

$process = Start-Process -FilePath $ImageJPath -ArgumentList @('--console','-batch',$macroArg) -WindowStyle Hidden -PassThru -Wait
if ($process.ExitCode -ne 0) {
    throw "ImageJ analysis failed with exit code $($process.ExitCode)."
}
if (-not (Test-Path -LiteralPath $OutputJson -PathType Leaf)) {
    throw "ImageJ did not create output JSON: $OutputJson"
}

return (Get-Content -LiteralPath $OutputJson -Raw -Encoding UTF8)
