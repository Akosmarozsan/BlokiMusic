#!/usr/bin/env sh
# MediaGrab inditasa macOS / Linux alatt
cd "$(dirname "$0")"
[ -d .venv ] || { python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt; }
. .venv/bin/activate
command -v ffmpeg >/dev/null || echo "[!] Az FFmpeg nincs telepitve (macOS: brew install ffmpeg, Linux: apt install ffmpeg)"
python -m mediagrab
