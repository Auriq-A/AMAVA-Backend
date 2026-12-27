$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = Join-Path $projectRoot ".venv\Scripts\python.exe"

if (-not (Test-Path -LiteralPath $python)) {
    throw "Virtual environment not found at $python. Create it and install requirements-desktop.txt first."
}

Set-Location -LiteralPath $projectRoot
& $python -m amava_desktop --checker
