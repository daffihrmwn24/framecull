#!/usr/bin/env bash
set -euo pipefail

# Build Python FastAPI AI sidecar binary for macOS (Apple Silicon / Intel)
ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
ARCH="$(uname -m)"

if [ "$ARCH" = "arm64" ]; then
  TARGET_TRIPLE="aarch64-apple-darwin"
else
  TARGET_TRIPLE="x86_64-apple-darwin"
fi

echo "==> Building FrameCull Python sidecar for $TARGET_TRIPLE..."
cd "$ROOT_DIR/engine"

if [ ! -d ".venv" ]; then
  python3 -m venv .venv
fi
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt pyinstaller

pyinstaller \
  --noconfirm \
  --onefile \
  --name "framecull-engine-$TARGET_TRIPLE" \
  --add-data "presets/presets.json:presets" \
  --hidden-import "uvicorn.logging" \
  --hidden-import "uvicorn.loops.auto" \
  --hidden-import "uvicorn.protocols.http.auto" \
  --hidden-import "uvicorn.lifespan.on" \
  main.py

mkdir -p "$ROOT_DIR/src-tauri/binaries"
cp "dist/framecull-engine-$TARGET_TRIPLE" "$ROOT_DIR/src-tauri/binaries/framecull-engine-$TARGET_TRIPLE"
chmod +x "$ROOT_DIR/src-tauri/binaries/framecull-engine-$TARGET_TRIPLE"

echo "==> Sidecar siap di src-tauri/binaries/framecull-engine-$TARGET_TRIPLE"
