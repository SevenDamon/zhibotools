@echo off
setlocal
cd /d "%~dp0"

set "PYEXE=%~dp0headcam\.venv\Scripts\python.exe"
if not exist "%PYEXE%" (
    echo [ERROR] Python environment not found. Run headcam\install.bat first.
    pause
    exit /b 1
)

"%PYEXE%" "%~dp0tools\build_exe.py"
if errorlevel 1 (
    echo.
    echo [ERROR] Build failed.
    pause
    exit /b 1
)

echo.
echo Build complete. See dist\ folder for the EXE.
pause
exit /b 0
