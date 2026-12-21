#!/usr/bin/env sh
# BlokiMusic inditasa macOS / Linux alatt
cd "$(dirname "$0")"
[ -d .venv ] || { python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt; }
. .venv/bin/activate
# Ha az FFmpeg hianyzik, a program elso inditaskor a beallito varazsloval letolti (Linux),
# macOS-en a varazslo a brew install ffmpeg parancsot mutatja.
python -m blokimusic
