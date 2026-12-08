#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

if command -v pyinstaller >/dev/null 2>&1; then
  PYINSTALLER_CMD=(pyinstaller)
elif command -v uv >/dev/null 2>&1; then
  PYINSTALLER_CMD=(uv run --python "$(command -v python3)" --with pyinstaller pyinstaller)
else
  echo "Error: PyInstaller not found. Install it with: pip install pyinstaller" >&2
  exit 1
fi

"${PYINSTALLER_CMD[@]}" \
  --noconfirm \
  --clean \
  --onefile \
  --windowed \
  --name LabPrepare-linux \
  app.py

echo "Linux build ready: $ROOT_DIR/dist/LabPrepare-linux"
