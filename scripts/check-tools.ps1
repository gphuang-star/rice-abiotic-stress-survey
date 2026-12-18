[CmdletBinding()]
param()

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'resolve-python.ps1')

function Test-CommandPath {
    param([string]$Name)
    $command = Get-Command $Name -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($command) { return $command.Source }
    return $null
}

$checks = [ordered]@{}
$checks.builtin_image_analyzer = $true
$checks.powershell = $PSVersionTable.PSVersion.ToString()
try {
    Add-Type -AssemblyName System.Drawing
    $checks.system_drawing = [System.Drawing.Bitmap].FullName
} catch {
    $checks.system_drawing = $null
}

$roots = @($env:AGRIVISION_HOME | Where-Object { $_ })
$checks.agrivision_roots = $roots
$checks.python = $null
try { $checks.python = Resolve-RicePython }
catch { $checks.python_error = $_.Exception.Message }

$plantCvPython = if ($env:AGRIVISION_HOME) { Join-Path $env:AGRIVISION_HOME 'Python311\python.exe' }
$checks.plantcv = $null
try {
    $checks.plantcv = Resolve-RicePython -PythonPath $plantCvPython -Probe 'import cv2, numpy; from plantcv import plantcv' -Dependencies 'OpenCV, NumPy and PlantCV'
} catch {
    $checks.plantcv_error = $_.Exception.Message
}

$imagejCandidates = New-Object System.Collections.Generic.List[string]
foreach ($name in @('ImageJ-win64.exe','fiji.exe','ImageJ.exe')) {
    $found = Test-CommandPath $name
    if ($found) { $imagejCandidates.Add($found) }
}
foreach ($root in $roots) {
    foreach ($relative in @('ImageJ\ImageJ\ImageJ.exe','ImageJ\ImageJ-win64.exe','Fiji.app\ImageJ-win64.exe','Fiji.app\fiji.exe')) {
        $candidate = Join-Path $root $relative
        if (Test-Path -LiteralPath $candidate -PathType Leaf) { $imagejCandidates.Add($candidate) }
    }
}
foreach ($base in @($env:ProgramFiles, ${env:ProgramFiles(x86)}, $env:LOCALAPPDATA)) {
    if (-not $base) { continue }
    foreach ($relative in @('Fiji.app\ImageJ-win64.exe','Fiji.app\fiji.exe','ImageJ\ImageJ.exe')) {
        $candidate = Join-Path $base $relative
        if (Test-Path -LiteralPath $candidate -PathType Leaf) { $imagejCandidates.Add($candidate) }
    }
}
$checks.imagej_fiji = @($imagejCandidates | Select-Object -Unique)

$assessCandidates = New-Object System.Collections.Generic.List[string]
foreach ($base in @($env:ProgramFiles, ${env:ProgramFiles(x86)}, $env:LOCALAPPDATA)) {
    if (-not $base) { continue }
    foreach ($relative in @('Assess\Assess.exe','APS Assess\Assess.exe')) {
        $candidate = Join-Path $base $relative
        if (Test-Path -LiteralPath $candidate -PathType Leaf) { $assessCandidates.Add($candidate) }
    }
}
$checks.assess = @($assessCandidates | Select-Object -Unique)
$checks.leaf_doctor = 'external_manual_or_mobile_tool'
$checks.recommended_mvp = @('builtin_image_analyzer','python')
$checks.external_required_for_mvp = $false
$checks.assess_required = $false

$checks | ConvertTo-Json -Depth 6
