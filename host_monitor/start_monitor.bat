@echo off
setlocal
cd /d "%~dp0"
python app.py
if errorlevel 1 (
  echo.
  echo [ERROR] Failed to start app.py. Check Python 3 and pyserial.
  pause
)
