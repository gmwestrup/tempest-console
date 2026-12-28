@echo off
REM Run once as Administrator: lets Windows receive the Tempest hub's UDP broadcasts.
netsh advfirewall firewall delete rule name="Tempest Console UDP 50222" >nul 2>&1
netsh advfirewall firewall add rule name="Tempest Console UDP 50222" dir=in action=allow protocol=UDP localport=50222 profile=private,domain
echo.
echo If you turned on "Let phones/tablets view the dashboard", this also opens the dashboard port:
netsh advfirewall firewall delete rule name="Tempest Console dashboard 8650" >nul 2>&1
netsh advfirewall firewall add rule name="Tempest Console dashboard 8650" dir=in action=allow protocol=TCP localport=8650 profile=private
pause
