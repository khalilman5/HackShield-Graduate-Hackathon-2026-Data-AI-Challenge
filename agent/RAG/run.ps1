# Run with an installed Python or the portable runtime prepared for this project.
$ErrorActionPreference = 'Stop'
$ragEntry = Join-Path $PSScriptRoot 'rag.py'
$portablePython = Join-Path $env:TEMP 'vericlaim-python-3.12.8/python.exe'
$ragPython = $null
$ragPrefix = @()
if ($env:PYTHON) {
    $ragPython = $env:PYTHON
} elseif (Test-Path -LiteralPath $portablePython) {
    $ragPython = $portablePython
} else {
    foreach ($commandName in @('python', 'python3', 'py')) {
        $command = Get-Command $commandName -ErrorAction SilentlyContinue
        if ($command) {
            $prefix = @()
            if ($commandName -eq 'py') { $prefix = @('-3') }
            $version = & $command.Source @prefix -c 'import sys; print(sys.version_info.major)' 2>$null
            if ($LASTEXITCODE -eq 0 -and $version -eq '3') {
                $ragPython = $command.Source
                $ragPrefix = $prefix
                break
            }
        }
    }
}
if (-not $ragPython) {
    throw 'Install Python 3.11 or 3.12 and agent/RAG/requirements.txt, or set PYTHON to your environment executable.'
}
& $ragPython @ragPrefix $ragEntry @args
exit $LASTEXITCODE
