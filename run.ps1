param([int]$Port = 8000)

$ErrorActionPreference = 'Stop'
$projectDirectory = $PSScriptRoot
$pythonExecutable = Join-Path $projectDirectory '.venv\Scripts\python.exe'

if (!(Test-Path -LiteralPath $pythonExecutable)) {
    $pythonExecutable = $null
    $launcher = Get-Command py -ErrorAction SilentlyContinue
    if ($launcher) {
        try {
            $installedPython = & $launcher.Source -3.12 -c 'import sys; print(sys.executable)' 2>$null
        } catch {
            $installedPython = $null
        }
        if ($LASTEXITCODE -eq 0 -and $installedPython) {
            $pythonExecutable = $installedPython | Select-Object -Last 1
        }
    }
    if (!$pythonExecutable) {
        # Local development fallback; judges should install Python and create .venv.
        $temporaryPython = Join-Path $env:TEMP 'vericlaim-python-3.12.8\python.exe'
        if (Test-Path -LiteralPath $temporaryPython) {
            $pythonExecutable = $temporaryPython
        }
    }
}

if (!$pythonExecutable) {
    throw 'Python 3.12 is missing. Install it, then run: py -3.12 -m venv .venv'
}

& $pythonExecutable -c 'import fastapi, uvicorn, pydantic, multipart'
if ($LASTEXITCODE -ne 0) {
    throw "Web packages are missing. Run: & '$pythonExecutable' -m pip install -r requirements.txt"
}

Write-Host "Starting VeriClaim at http://127.0.0.1:$Port"
& $pythonExecutable -m uvicorn app.api:app --app-dir $projectDirectory --host 127.0.0.1 --port $Port
exit $LASTEXITCODE
