@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

REM Find a Python that has tkinter, then launch the GUI.
REM Keep this file CRLF + ASCII only:
REM   - cmd.exe mangles bare-LF batch files (labels/goto/for all break)
REM   - non-ASCII bytes break under some console code pages, so the folder
REM     name is passed as a python escape instead of literal Chinese.

set "PYEXE="
for /f "usebackq delims=" %%i in (`where python 2^>nul`) do (
  if not defined PYEXE (
    "%%i" -c "import tkinter" >nul 2>nul
    if !errorlevel!==0 set "PYEXE=%%i"
  )
)

if not defined PYEXE (
  for /f "usebackq delims=" %%i in (`where py 2^>nul`) do (
    if not defined PYEXE (
      "%%i" -3 -c "import tkinter" >nul 2>nul
      if !errorlevel!==0 set "PYEXE=%%i -3"
    )
  )
)

if not defined PYEXE (
  echo [ERROR] No Python with tkinter found.
  echo Install Python from python.org and check "tcl/tk and IDLE".
  pause
  exit /b 1
)

echo Using: !PYEXE!
!PYEXE! -c "import os,runpy,sys;p=sys.argv[1].strip(chr(34));d=os.path.join(p,'\u7a0b\u5e8f');sys.path.insert(0,d);runpy.run_path(os.path.join(d,'MusicDownloader.py'),run_name='__main__')" "%~dp0"
if errorlevel 1 (
  echo.
  echo [ERROR] Program exited with an error. See message above.
  pause
)
endlocal
