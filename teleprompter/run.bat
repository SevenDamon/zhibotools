@echo off
setlocal
cd /d "%~dp0"

rem Reuse headcam's Python environment (PySide6 already installed).
rem Keep this folder and the headcam folder in the same directory.
set "PYTHONPATH=%~dp0..\headcam\pylibs"
set "PYEXE="

if exist "%~dp0..\headcam\.venv\Scripts\pythonw.exe" set "PYEXE=%~dp0..\headcam\.venv\Scripts\pythonw.exe"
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

start "" "%PYEXE%" "%~dp0teleprompter.py" %*
endlocal
