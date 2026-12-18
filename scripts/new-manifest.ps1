[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$InputDir,

    [Parameter(Mandatory = $true)]
    [string]$OutputCsv,

    [string]$Filter = '*.jpg,*.jpeg,*.png,*.bmp',

    [double]$ExcludeBottomPercent = 0.0,

    [ValidateSet('drought','cold','flood')]
    [string]$StressType = 'drought',

    [string]$BatchId = 'B01',

    [ValidateSet('front','top')]
    [string]$ViewAngle = 'front'
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$inputRoot = (Resolve-Path -LiteralPath $InputDir).Path
$extensions = @($Filter -split ',' | ForEach-Object { $_.Trim().ToLowerInvariant().TrimStart('*') })
$files = Get-ChildItem -LiteralPath $inputRoot -File -Recurse | Where-Object { $extensions -contains $_.Extension.ToLowerInvariant() } | Sort-Object FullName

$rows = foreach ($file in $files) {
    [pscustomobject][ordered]@{
        sample_id = $file.BaseName
        stress_type = $StressType
        batch_id = $BatchId
        plot_id = if ($file.Directory.FullName -eq $inputRoot) { 'ALL' } else { $file.Directory.Name }
        treatment_name = ''
        is_ck = 0
        pot_id = $file.BaseName
        timepoint = ''
        view_angle = $ViewAngle
        replicate = ''
        stress_intensity = ''
        stress_duration = ''
        recovery_days = ''
        analysis_engine = 'builtin'
        image_path = $file.FullName
        crop_x = 0
        crop_y = 0
        crop_width = 0
        crop_height = 0
        exclude_bottom_percent = $ExcludeBottomPercent
        measurement_json = ''
    }
}

$outputPath = [System.IO.Path]::GetFullPath($OutputCsv)
$parent = Split-Path -Parent $outputPath
if ($parent) { New-Item -ItemType Directory -Path $parent -Force | Out-Null }
$rows | Export-Csv -LiteralPath $outputPath -NoTypeInformation -Encoding UTF8
"Wrote $(@($rows).Count) samples to $outputPath"
