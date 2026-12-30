#!/usr/bin/env bash
set -euo pipefail

# Build 100% Offline macOS .dmg installer (Frontend + Python Sidecar + Tauri v2)
ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT_DIR"

echo "==> [1/3] Build Python Sidecar..."
bash "$ROOT_DIR/scripts/build-sidecar-macos.sh"

echo "==> [2/3] Install Frontend Dependencies..."
npm install

echo "==> [3/3] Build Tauri macOS .dmg..."
npm run tauri build -- --bundles dmg

echo "==> Selesai! File .dmg tersedia di:"
ls -lh "$ROOT_DIR"/src-tauri/target/release/bundle/dmg/*.dmg
