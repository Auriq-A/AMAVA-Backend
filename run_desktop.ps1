# AMAVA desktop launcher
$ErrorActionPreference = "Stop"

if (-not (Test-Path -LiteralPath ".venv\Scripts\python.exe")) {
    throw "Virtual environment not found. Create .venv and install requirements-desktop.txt first."
}

& ".venv\Scripts\python.exe" -m amava_desktop
