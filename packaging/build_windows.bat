@echo off
rem BlokiMusic.exe + BlokiMusic-Setup.exe keszitese (ugyanaz, amit a GitHub Actions is futtat).
rem Kell hozza: Python 3.11+, es a telepitohoz Inno Setup 6.6+ (https://jrsoftware.org).
cd /d "%~dp0.."
if not exist .venv py -3 -m venv .venv
call .venv\Scripts\activate.bat
python -m pip install -r requirements.txt pyinstaller
python packaging\version_info.py build\version_info.txt
pyinstaller --noconfirm --windowed --name BlokiMusic --paths . ^
  --icon blokimusic\assets\icon.ico --add-data "blokimusic\assets;blokimusic\assets" ^
  --version-file build\version_info.txt ^
  --collect-submodules yt_dlp --collect-data yt_dlp --additional-hooks-dir packaging\hooks ^
  packaging\run_blokimusic.py
rem US-41: deno (JavaScript-futtato a YouTube-hoz), rogzitett verzio es SHA-256
python packaging\get_deno.py dist\BlokiMusic\deno
for /f %%v in ('python -c "import blokimusic; print(blokimusic.__version__)"') do set VER=%%v
where iscc >nul 2>nul && iscc /DAppVersion=%VER% packaging\blokimusic.iss
echo.
echo Program: dist\BlokiMusic\BlokiMusic.exe
echo Telepito (ha van Inno Setup): dist\installer\BlokiMusic-Setup.exe
pause
