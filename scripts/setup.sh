#!/usr/bin/env bash
# One-time setup for Prism's local voice and music. No API key, no account.
# Makes a private Python env in ~/.prism (or $PRISM_HOME) with numpy, kokoro-onnx, faster-whisper
# and yt-dlp (Whisper downloads its model, ~145 MB for base, on first use),
# and downloads the Kokoro voice model (~340 MB, Apache-2.0). Safe to re-run.
set -euo pipefail
H="${PRISM_HOME:-$HOME/.prism}"
V="$H/venv"
K="$H/kokoro"
mkdir -p "$K"

if [ ! -x "$V/bin/python" ]; then
  # kokoro-onnx needs Python 3.10-3.13 (onnxruntime). uv fetches one if the system has none.
  if command -v uv >/dev/null; then
    uv venv --python 3.12 "$V" -q
  else
    PY=""
    for p in python3.13 python3.12 python3.11 python3.10; do command -v "$p" >/dev/null && { PY=$p; break; }; done
    [ -n "$PY" ] || { echo "Need Python 3.10-3.13 or uv (https://docs.astral.sh/uv/) to set up the voice." >&2; exit 1; }
    "$PY" -m venv "$V"
  fi
fi
PKGS="numpy kokoro-onnx faster-whisper yt-dlp"
if ! "$V/bin/python" -c "import numpy, kokoro_onnx, faster_whisper, yt_dlp" 2>/dev/null; then
  echo "installing $PKGS into $V"
  if command -v uv >/dev/null; then uv pip install --python "$V/bin/python" -q $PKGS
  else "$V/bin/python" -m pip install -q --upgrade pip $PKGS; fi
fi

URL=https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0
for f in kokoro-v1.0.onnx voices-v1.0.bin; do
  if [ ! -s "$K/$f" ]; then
    echo "downloading $f"
    curl -fL --progress-bar -o "$K/$f.part" "$URL/$f"
    mv "$K/$f.part" "$K/$f"
  fi
done
echo "Prism voice + music ready in $H"
