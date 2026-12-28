@echo off
setlocal
REM Builds dist\TempestConsole\TempestConsole.exe
REM Everything is also written to build_log.txt in this folder.
cd /d "%~dp0.."
set "LOG=%CD%\build_log.txt"
echo Tempest Console build %date% %time% > "%LOG%"

echo %CD% | find /i "\Temp\" >nul
if not errorlevel 1 (
  echo.
  echo This looks like it is running from inside the zip file.
  echo Right-click TempestConsole.zip, choose Extract All, then run build.bat from the extracted folder.
  goto fail
)

where python >nul 2>&1
if errorlevel 1 (
  echo Python was not found. Install it from python.org and tick "Add python.exe to PATH".
  goto fail
)
echo Using:
python --version
python --version >> "%LOG%" 2>&1

if not exist ".venv\Scripts\python.exe" (
  echo Creating a private Python environment...
  python -m venv .venv >> "%LOG%" 2>&1
)
if not exist ".venv\Scripts\python.exe" (
  echo Could not create the Python environment.
  goto fail
)
set "PY=.venv\Scripts\python.exe"

echo Updating pip...
"%PY%" -m pip install --upgrade pip >> "%LOG%" 2>&1

echo Installing required packages...
"%PY%" -m pip install -r requirements.txt pyinstaller >> "%LOG%" 2>&1
if errorlevel 1 (
  echo FAILED installing the required packages.
  goto fail
)

echo Installing optional packages...
"%PY%" -m pip install pywebview >> "%LOG%" 2>&1
if errorlevel 1 echo   - App window package not available for this Python. The app will open in your web browser instead.
"%PY%" -m pip install ephem >> "%LOG%" 2>&1
if errorlevel 1 echo   - Moon-times package not available for this Python. Moon times will use built-in approximations.

echo Building the program - this takes a few minutes...
"%PY%" -m PyInstaller --noconfirm --clean --windowed --name TempestConsole ^
  --add-data "tempest_console\templates;tempest_console\templates" ^
  --add-data "tempest_console\static;tempest_console\static" ^
  --add-data "tempest_console\wd\templates;tempest_console\wd\templates" ^
  --add-data "tempest_console\wd\wd_tag_samples.json;tempest_console\wd" ^
  --icon "windows\TempestConsole.ico" ^
  --hidden-import plyer.platforms.win.notification ^
  --hidden-import ephem ^
  run_console.py >> "%LOG%" 2>&1

if not exist "dist\TempestConsole\TempestConsole.exe" (
  echo The build step FAILED.
  goto fail
)
echo.
echo SUCCESS. Your program is here:
echo   %CD%\dist\TempestConsole\TempestConsole.exe
echo.
pause
exit /b 0

:fail
echo.
echo Details are in build_log.txt in the main Tempest Console folder. Send that file and I can tell you what went wrong.
echo.
pause
exit /b 1
