@echo off
setlocal
cd /d "%~dp0"

rem Live toolbox: HeadCam + TelePrompter + KeyShow, managed from one tray launcher.
set "PYTHONPATH=%~dp0headcam\pylibs"
set "PYEXE="

if exist "%~dp0headcam\.venv\Scripts\pythonw.exe" set "PYEXE=%~dp0headcam\.venv\Scripts\pythonw.exe"
if not defined PYEXE (
    where pythonw >nul 2>nul
    if not errorlevel 1 set "PYEXE=pythonw"
)
if not defined PYEXE (
    where python >nul 2>nul
    if not errorlevel 1 set "PYEXE=python"
)
if not defined PYEXE (
    echo [ERROR] Python not found. Please run headcam\install.bat first.
    pause
    exit /b 1
)

start "" "%PYEXE%" "%~dp0launcher.py" %*
endlocal
