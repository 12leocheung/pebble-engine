@echo off
setlocal
cd /d "%~dp0"

echo Generating application icon...
python tools\make_icon.py
if errorlevel 1 goto :error

echo Installing build dependency...
python -m pip install --quiet pyinstaller
if errorlevel 1 goto :error

echo Building Pebble.exe...
python -m PyInstaller --noconfirm --clean Pebble.spec
if errorlevel 1 goto :error

echo.
echo Build complete: dist\Pebble\Pebble.exe
pause
exit /b 0

:error
echo.
echo Build failed.
pause
exit /b 1
