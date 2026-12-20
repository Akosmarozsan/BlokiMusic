@echo off
rem MediaGrab inditasa Windowson (elso inditaskor telepiti a fuggosegeket)
cd /d "%~dp0"
if not exist .venv (
    py -3 -m venv .venv || python -m venv .venv
    call .venv\Scripts\activate.bat
    python -m pip install --upgrade pip
    python -m pip install -r requirements.txt
) else (
    call .venv\Scripts\activate.bat
)
where ffmpeg >nul 2>nul || echo [!] Az FFmpeg nincs telepitve. Telepites: winget install ffmpeg
start "" pythonw -m mediagrab
