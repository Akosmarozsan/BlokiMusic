@echo off
rem Egyetlen MediaGrab.exe keszitese PyInstallerrel. Eredmeny: dist\MediaGrab\MediaGrab.exe
rem Ha az ffmpeg.exe es ffprobe.exe a dist\MediaGrab\ffmpeg\ mappaba kerul, a program azt hasznalja.
cd /d "%~dp0"
if not exist .venv py -3 -m venv .venv
call .venv\Scripts\activate.bat
python -m pip install -r requirements.txt pyinstaller
pyinstaller --noconfirm --windowed --name MediaGrab ^
  --collect-submodules yt_dlp --collect-data yt_dlp ^
  run_mediagrab.py
echo.
echo Kesz: dist\MediaGrab\MediaGrab.exe
echo Tipp: masold az ffmpeg.exe-t es az ffprobe.exe-t a dist\MediaGrab\ffmpeg\ mappaba.
pause
