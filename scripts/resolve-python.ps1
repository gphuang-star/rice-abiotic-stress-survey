function Resolve-RicePython {
    param(
        [string]$PythonPath,
        [string]$Probe = 'from PIL import Image',
        [string]$Dependencies = 'Pillow'
    )

    if ($PythonPath) {
        if (Test-Path -LiteralPath $PythonPath -PathType Leaf) {
            $candidates = @((Resolve-Path -LiteralPath $PythonPath).Path)
        } else {
            $candidates = @(Get-Command -Name $PythonPath -CommandType Application -ErrorAction SilentlyContinue | ForEach-Object Source)
        }
    } else {
        $candidates = @(Get-Command -Name 'python.exe' -All -CommandType Application -ErrorAction SilentlyContinue | ForEach-Object Source)
    }

    foreach ($candidate in $candidates) {
        if ($candidate -match '\\Microsoft\\WindowsApps\\python\.exe$') { continue }
        try {
            & $candidate -B -c $Probe 2>$null | Out-Null
            if ($LASTEXITCODE -eq 0) { return $candidate }
        } catch {
            continue
        }
    }

    if (-not $PythonPath) {
        $launcher = Get-Command -Name 'py.exe' -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($launcher) {
            try {
                $executable = & $launcher.Source -3 -B -c "import sys; $Probe; print(sys.executable)" 2>$null
                if ($LASTEXITCODE -eq 0 -and $executable -and (Test-Path -LiteralPath $executable -PathType Leaf)) {
                    return $executable
                }
            } catch {
                # Keep the actionable dependency error below for unavailable runtimes.
            }
        }
    }

    if ($PythonPath) { throw "Configured Python '$PythonPath' could not run with $Dependencies. Check the path and install the dependencies in that interpreter." }
    throw "Python with $Dependencies was not found. Activate the project virtual environment or pass the explicit Python executable. See README.md."
}
