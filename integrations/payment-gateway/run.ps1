# Quick sanity for this integration only. Usage: .\run.ps1 [--platform android|ios] [--device <udid>] [--mode appium]
$ErrorActionPreference = "Stop"
& (Join-Path $PSScriptRoot "..\..\mobsanity.ps1") run $PSScriptRoot @args
exit $LASTEXITCODE
