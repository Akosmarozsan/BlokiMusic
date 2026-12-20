@echo off
rem Egyetlen mappas MediaGrab.exe keszitese PyInstallerrel.
rem Eredmeny: dist\MediaGrab\MediaGrab.exe  (a projekt gyokermappajaban)
rem Az FFmpeg-et a program elso inditaskor a beallito varazsloval letolti.
cd /d "%~dp0.."
if not exist .venv py -3 -m venv .venv
call .venv\Scripts\activate.bat
python -m pip install -r requirements.txt pyinstaller
pyinstaller --noconfirm --windowed --name MediaGrab --paths . ^
  --collect-submodules yt_dlp --collect-data yt_dlp ^
  packaging\run_mediagrab.py
echo.
echo Kesz: dist\MediaGrab\MediaGrab.exe
pause
