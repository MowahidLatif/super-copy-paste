# Builds dist\supercopypaste.exe (console CLI) and dist\SuperCopyPaste.exe (no console window).
# Code signing (reduces antivirus false positives) is milestone M3.
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
py -3 -m venv .venv-build
.\.venv-build\Scripts\Activate.ps1
pip install -q --upgrade pip
pip install -q ".[dev]"
pyinstaller --noconfirm --clean --onefile --name supercopypaste --collect-submodules supercopypaste --collect-data supercopypaste scripts\entry.py
pyinstaller --noconfirm --onefile --noconsole --name SuperCopyPaste --collect-submodules supercopypaste --collect-data supercopypaste scripts\entry.py
Write-Host "Built dist\supercopypaste.exe and dist\SuperCopyPaste.exe"
