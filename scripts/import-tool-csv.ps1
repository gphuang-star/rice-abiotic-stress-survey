[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$InputCsv,

    [Parameter(Mandatory = $true)]
    [string]$OutputDir,

    [Parameter(Mandatory = $true)]
    [string]$ToolName,

    [Parameter(Mandatory = $true)]
    [string]$SampleIdColumn,

    [string]$DeadRatioColumn,

    [string]$GreenRatioColumn,

    [string]$RollingColumn,

    [string]$WiltingColumn,

    [switch]$PercentInput
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

if (-not (Test-Path -LiteralPath $InputCsv -PathType Leaf)) {
    throw "Input CSV not found: $InputCsv"
}

$outputRoot = [System.IO.Path]::GetFullPath($OutputDir)
New-Item -ItemType Directory -Path $outputRoot -Force | Out-Null

function Get-ColumnValue {
    param([object]$Row, [string]$ColumnName)

    if ([string]::IsNullOrWhiteSpace($ColumnName)) { return $null }
    $property = $Row.PSObject.Properties[$ColumnName]
    if ($null -eq $property -or [string]::IsNullOrWhiteSpace([string]$property.Value)) { return $null }
    return [double]$property.Value
}

function Convert-PercentValue {
    param([object]$Value)
    if ($null -eq $Value) { return $null }
    return [double]$Value / 100.0
}

$rows = @(Import-Csv -LiteralPath $InputCsv -Encoding UTF8)
foreach ($row in $rows) {
    $sampleProperty = $row.PSObject.Properties[$SampleIdColumn]
    if ($null -eq $sampleProperty -or [string]::IsNullOrWhiteSpace([string]$sampleProperty.Value)) {
        throw "Row is missing sample id column '$SampleIdColumn'."
    }

    $sampleId = [string]$sampleProperty.Value
    $deadRatio = Get-ColumnValue -Row $row -ColumnName $DeadRatioColumn
    $greenRatio = Get-ColumnValue -Row $row -ColumnName $GreenRatioColumn
    $rolling = Get-ColumnValue -Row $row -ColumnName $RollingColumn
    $wilting = Get-ColumnValue -Row $row -ColumnName $WiltingColumn

    if ($PercentInput) {
        $deadRatio = Convert-PercentValue -Value $deadRatio
        $greenRatio = Convert-PercentValue -Value $greenRatio
    }

    $result = [pscustomobject][ordered]@{
        schema_version = '1.0'
        tool = $ToolName
        sample_id = $sampleId
        senescent_ratio = $deadRatio
        green_ratio = $greenRatio
        rolling_score = $rolling
        wilting_score = $wilting
        source_csv = (Resolve-Path -LiteralPath $InputCsv).Path
    }

    $resultPath = Join-Path $outputRoot ("$sampleId.json")
    $result | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $resultPath -Encoding UTF8
}

"Imported $($rows.Count) rows into $outputRoot"