@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
set "PYTHONUTF8=1"
if not exist "..\..\frontend\dist-admin\index.html" (
    pushd "..\..\frontend"
    call node_modules\.bin\tsc.cmd -p local-admin\tsconfig.json
    if errorlevel 1 goto failed
    call node_modules\.bin\vite.cmd build --config local-admin\vite.config.ts
    if errorlevel 1 goto failed
    popd
)
"..\..\backend\.venv\Scripts\python.exe" -B server.py
if errorlevel 1 goto failed
exit /b 0
:failed
echo Dashboard stopped. Check the error above.
pause
exit /b 1
