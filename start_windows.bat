@echo off
rem BlokiMusic inditasa Windowson (elso inditaskor telepiti a fuggosegeket)
cd /d "%~dp0"
if not exist .venv (
    py -3 -m venv .venv || python -m venv .venv
    call .venv\Scripts\activate.bat
    python -m pip install --upgrade pip
    python -m pip install -r requirements.txt
) else (
    call .venv\Scripts\activate.bat
)
rem Az FFmpeg-et a program elso inditaskor a beallito varazsloval tolti le, ha hianyzik.
start "" pythonw -m blokimusic
