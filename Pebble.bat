@echo off
setlocal
cd /d "%~dp0"
python main.py %*
if errorlevel 1 (
  echo.
  echo Pebble exited with an error. Check the messages above.
  pause
)
endlocal
