@echo off
REM Runs the app straight from source (no build needed).
cd /d "%~dp0.."
if not exist ".venv\Scripts\python.exe" (
  python -m venv .venv
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt
  ".venv\Scripts\python.exe" -m pip install pywebview
  ".venv\Scripts\python.exe" -m pip install ephem
)
".venv\Scripts\python.exe" run_console.py %*
if errorlevel 1 pause
