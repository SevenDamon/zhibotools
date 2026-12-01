@echo off
setlocal
cd /d "%~dp0"

echo ============================================
echo  Live Toolbox dependency installer
echo ============================================

echo.
echo [1/3] Checking Python ...
where python >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Python not found. Install Python 3.10+ first,
    echo         and check "Add python.exe to PATH".
    pause
    exit /b 1
)
python --version

echo.
echo [2/3] Creating virtual environment ...
python -m venv --without-pip .venv
if errorlevel 1 (
    echo [ERROR] Failed to create virtual environment.
    pause
    exit /b 1
)

echo.
echo [3/3] Downloading dependencies (PySide6 / OpenCV / NumPy / onnxruntime
echo       + face model + virtual-background matting model) ...
echo       This may take a while on slow networks ...
python tools\fetch_deps.py
if errorlevel 1 (
    echo [ERROR] Dependency installation failed.
    echo         If it is a network issue, set a proxy and retry:
    echo         set HTTPS_PROXY=http://127.0.0.1:port
    pause
    exit /b 1
)

echo.
echo Done! Double-click ..\run_all.bat to start the toolbox.
echo First run: ..\run_all.bat --demo  (preview without a camera)
pause
