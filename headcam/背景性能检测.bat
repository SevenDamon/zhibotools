@echo off
setlocal
cd /d "%~dp0"
set "PYTHONPATH=%~dp0pylibs"
set "PYEXE="

if exist "%~dp0.venv\Scripts\python.exe" set "PYEXE=%~dp0.venv\Scripts\python.exe"
if not defined PYEXE (
    where python >nul 2>nul
    if not errorlevel 1 set "PYEXE=python"
)
if not defined PYEXE (
    echo [ERROR] Python not found. Please run install.bat first.
    pause
    exit /b 1
)

"%PYEXE%" "%~dp0tools\bg_bench.py"
pause
endlocal
