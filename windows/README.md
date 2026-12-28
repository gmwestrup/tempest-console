# Windows scripts

| Script | What it does |
|---|---|
| `allow_firewall.bat` | **Run once as administrator.** Allows incoming UDP 50222 (the Tempest hub's broadcasts) and TCP 8650 (only used if you share the dashboard on your network). |
| `build.bat` | Builds `dist\TempestConsole\TempestConsole.exe` from source with PyInstaller. Creates a private `.venv` the first time. Writes everything to `build_log.txt`. |
| `run_from_source.bat` | Runs the app straight from source, with no build step. Extra arguments are passed on (`--background`, `--browser`). |
| `start_with_windows.bat` | Adds a Startup shortcut that runs Tempest Console in the background when you sign in. Works next to `TempestConsole.exe` (release zip) or with `dist\TempestConsole\TempestConsole.exe` (your own build). |
| `TempestConsole.ico` | The program icon. |

The scripts work from this `windows` folder; they switch to the repository's
main folder themselves. In the ready-made release zip, `allow_firewall.bat`
and `start_with_windows.bat` sit next to `TempestConsole.exe` instead.
