@echo off
rem MediaGrab.exe + MediaGrab-Setup.exe keszitese (ugyanaz, amit a GitHub Actions is futtat).
rem Kell hozza: Python 3.11+, es a telepitohoz Inno Setup 6.6+ (https://jrsoftware.org).
cd /d "%~dp0.."
if not exist .venv py -3 -m venv .venv
call .venv\Scripts\activate.bat
python -m pip install -r requirements.txt pyinstaller
pyinstaller --noconfirm --windowed --name MediaGrab --paths . ^
  --icon mediagrab\assets\icon.ico --add-data "mediagrab\assets;mediagrab\assets" ^
  --collect-submodules yt_dlp --collect-data yt_dlp ^
  packaging\run_mediagrab.py
for /f %%v in ('python -c "import mediagrab; print(mediagrab.__version__)"') do set VER=%%v
where iscc >nul 2>nul && iscc /DAppVersion=%VER% packaging\mediagrab.iss
echo.
echo Program: dist\MediaGrab\MediaGrab.exe
echo Telepito (ha van Inno Setup): dist\installer\MediaGrab-Setup.exe
pause
