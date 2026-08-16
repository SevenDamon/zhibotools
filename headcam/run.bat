@echo off
setlocal
cd /d "%~dp0"

set "PYTHONPATH=%~dp0pylibs"
set "PYEXE="

if exist "%~dp0.venv\Scripts\pythonw.exe" set "PYEXE=%~dp0.venv\Scripts\pythonw.exe"
if not defined PYEXE (
    where pythonw >nul 2>nul
    if not errorlevel 1 set "PYEXE=pythonw"
)
if not defined PYEXE (
    where python >nul 2>nul
    if not errorlevel 1 set "PYEXE=python"
)
if not defined PYEXE (
    echo [ERROR] Python not found. Please run install.bat first.
    pause
    exit /b 1
)

start "" "%PYEXE%" "%~dp0headcam.py" %*
endlocal
