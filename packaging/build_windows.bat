@echo off
rem BlokiToki.exe + BlokiToki-Setup.exe keszitese (ugyanaz, amit a GitHub Actions is futtat).
rem Kell hozza: Python 3.11+, es a telepitohoz Inno Setup 6.6+ (https://jrsoftware.org).
cd /d "%~dp0.."
if not exist .venv py -3 -m venv .venv
call .venv\Scripts\activate.bat
python -m pip install -r requirements.txt pyinstaller
pyinstaller --noconfirm --windowed --name BlokiToki --paths . ^
  --icon blokitoki\assets\icon.ico --add-data "blokitoki\assets;blokitoki\assets" ^
  --collect-submodules yt_dlp --collect-data yt_dlp ^
  packaging\run_blokitoki.py
for /f %%v in ('python -c "import blokitoki; print(blokitoki.__version__)"') do set VER=%%v
where iscc >nul 2>nul && iscc /DAppVersion=%VER% packaging\blokitoki.iss
echo.
echo Program: dist\BlokiToki\BlokiToki.exe
echo Telepito (ha van Inno Setup): dist\installer\BlokiToki-Setup.exe
pause
