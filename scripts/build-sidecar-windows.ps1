$ErrorActionPreference = "Stop"

# Build Python FastAPI AI sidecar binary for Windows (x86_64)
$RootDir = Split-Path -Parent $PSScriptRoot
$TargetTriple = "x86_64-pc-windows-msvc"

Write-Host "==> Building FrameCull Python sidecar for $TargetTriple..."
Set-Location "$RootDir\engine"

if (-not (Test-Path ".venv")) {
    py -3.11 -m venv .venv
}
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt pyinstaller

pyinstaller `
  --noconfirm `
  --onefile `
  --name "framecull-engine-$TargetTriple" `
  --add-data "presets/presets.json;presets" `
  --hidden-import "uvicorn.logging" `
  --hidden-import "uvicorn.loops.auto" `
  --hidden-import "uvicorn.protocols.http.auto" `
  --hidden-import "uvicorn.lifespan.on" `
  main.py

New-Item -ItemType Directory -Force -Path "$RootDir\src-tauri\binaries" | Out-Null
Copy-Item "dist\framecull-engine-$TargetTriple.exe" "$RootDir\src-tauri\binaries\framecull-engine-$TargetTriple.exe" -Force

Write-Host "==> Sidecar siap di src-tauri\binaries\framecull-engine-$TargetTriple.exe"
