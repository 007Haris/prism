#!/usr/bin/env bash
# Runs Prism tests offline against a local fake server (needs ffmpeg; render tests also need Chrome).
set -euo pipefail
cd "$(dirname "$0")/.."
python3 tests/test_prism.py
