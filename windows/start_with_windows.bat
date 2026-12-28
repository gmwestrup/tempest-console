@echo off
REM Adds a Startup shortcut so Tempest Console runs in the background when you sign in.
REM Logging and website uploads keep running; open http://127.0.0.1:8650 to view.
set "EXE=%~dp0..\dist\TempestConsole\TempestConsole.exe"
if not exist "%EXE%" set "EXE=%~dp0TempestConsole.exe"
powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Startup')+'\Tempest Console.lnk');$s.TargetPath='%EXE%';$s.Arguments='--background';$s.Save()"
echo Startup shortcut created for %EXE%
pause
