@echo off
setlocal
"%~dp0..\..\backend\.venv\Scripts\python.exe" -I -B "%~dp0quick_tunnel.py" restart
set "rc=%errorlevel%"
if /i not "%~1"=="--quiet" pause
exit /b %rc%
