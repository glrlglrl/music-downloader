@echo off
chcp 936 >nul
setlocal
REM Restart Edge with remote debugging port so the downloader can reuse your login.
echo This will CLOSE all Edge windows and reopen Edge with debug port 9222.
echo Press Ctrl+C now to cancel, or
pause

taskkill /f /im msedge.exe >nul 2>&1
timeout /t 2 /nobreak >nul

set "EDGE=%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"
if not exist "%EDGE%" set "EDGE=%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"
if not exist "%EDGE%" (
  echo [ERROR] Edge executable not found.
  pause
  exit /b 1
)

start "" "%EDGE%" --remote-debugging-port=9222
timeout /t 3 /nobreak >nul
echo Edge started with debug port 9222. You can now use "Auto pan download" without login.
timeout /t 3 /nobreak >nul
endlocal
