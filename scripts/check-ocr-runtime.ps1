[CmdletBinding()]
param(
    [string]$AutoRiceRoot = $env:RICE_AUTO_RICE_ROOT,
    [string]$PythonPath,
    [string]$ModelRoot = $env:RICE_OCR_MODEL_ROOT
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$scriptRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
. (Join-Path $scriptRoot 'resolve-python.ps1')
$renameScript = Join-Path $scriptRoot 'ocr-rename.py'
if (-not $ModelRoot -and $AutoRiceRoot) { $ModelRoot = Join-Path $AutoRiceRoot 'resources\inference' }
if (-not $PythonPath -and $AutoRiceRoot) {
    $legacyPython = Join-Path $AutoRiceRoot 'Python\python.exe'
    if (Test-Path -LiteralPath $legacyPython -PathType Leaf) { $PythonPath = $legacyPython }
}

$python = $null
$pythonError = $null
try {
    $probe = 'from PIL import Image; import numpy; from importlib.metadata import version; assert version("paddleocr").split(".")[0] == "2"; import paddle; from paddleocr import PaddleOCR'
    $python = Resolve-RicePython -PythonPath $PythonPath -Probe $probe -Dependencies 'Pillow, NumPy, PaddlePaddle and PaddleOCR 2.x'
} catch {
    $pythonError = $_.Exception.Message
}

$result = [pscustomobject][ordered]@{
    auto_rice_root = $AutoRiceRoot
    model_root = $ModelRoot
    python = $python
    python_ready = [bool]$python
    python_error = $pythonError
    det_model_exists = $ModelRoot -and (Test-Path -LiteralPath (Join-Path $ModelRoot 'ch_PP-OCRv3_det_infer') -PathType Container)
    rec_model_exists = $ModelRoot -and (Test-Path -LiteralPath (Join-Path $ModelRoot 'ch_PP-OCRv3_rec_infer') -PathType Container)
    cls_model_exists = $ModelRoot -and (Test-Path -LiteralPath (Join-Path $ModelRoot 'ch_ppocr_mobile_v2.0_cls_infer') -PathType Container)
    rename_script_exists = Test-Path -LiteralPath $renameScript -PathType Leaf
}
$result | Add-Member -NotePropertyName status -NotePropertyValue $(if ($result.python_ready -and $result.det_model_exists -and $result.rec_model_exists -and $result.cls_model_exists -and $result.rename_script_exists) { 'PASS' } else { 'FAIL' })
$result | ConvertTo-Json -Depth 4
if ($result.status -ne 'PASS') { exit 2 }
