# mobsanity launcher (Windows). Usage: .\mobsanity.ps1 devices | new | list | run | run-all | setup-cert | sessions
$ErrorActionPreference = "Stop"
$py = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) {
    Write-Host "Virtual env missing - creating it and installing requirements (one time) ..."
    python -m venv (Join-Path $PSScriptRoot ".venv")
    & $py -m pip install --quiet --upgrade pip
    & $py -m pip install --quiet -r (Join-Path $PSScriptRoot "requirements.txt")
}
& $py -m mobsanity @args
exit $LASTEXITCODE
