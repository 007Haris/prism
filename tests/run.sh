#!/usr/bin/env bash
# Runs Zoetrope tests offline against a local fake server (needs ffmpeg; render tests also need Chrome).
set -euo pipefail
cd "$(dirname "$0")/.."
python3 tests/test_zoetrope.py
