$ErrorActionPreference = "Stop"

# Build 100% Offline Windows .exe (NSIS) installer
$RootDir = Split-Path -Parent $PSScriptRoot
Set-Location $RootDir

Write-Host "==> [1/3] Build Python Sidecar..."
& "$RootDir\scripts\build-sidecar-windows.ps1"

Write-Host "==> [2/3] Install Frontend Dependencies..."
npm install

Write-Host "==> [3/3] Build Tauri Windows .exe (NSIS)..."
npm run tauri build -- --bundles nsis

Write-Host "==> Selesai! File .exe tersedia di:"
Get-ChildItem "$RootDir\src-tauri\target\release\bundle\nsis\*.exe"
