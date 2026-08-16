@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

set "PYEXE=%~dp0headcam\.venv\Scripts\python.exe"
if not exist "%PYEXE%" (
    echo [ERROR] Python environment not found. Run headcam\install.bat first.
    pause
    exit /b 1
)

set "PYTHONPATH=%~dp0headcam\pylibs"
"%PYEXE%" -m PyInstaller --version >nul 2>nul
if errorlevel 1 (
    echo PyInstaller not found. Installing build dependency ...
    "%PYEXE%" -m ensurepip --upgrade
    if errorlevel 1 goto :build_error
    "%PYEXE%" -m pip install pyinstaller
    if errorlevel 1 goto :build_error
)

"%PYEXE%" -m PyInstaller ^
  --noconfirm ^
  --clean ^
  --onefile ^
  --windowed ^
  --name "直播工具箱_测试版" ^
  --paths "%~dp0headcam\pylibs" ^
  --add-data "%~dp0assets;assets" ^
  --add-data "%~dp0headcam\face_detection_yunet_2023mar.onnx;headcam" ^
  "%~dp0launcher.py"

if errorlevel 1 goto :build_error

echo.
echo Build complete: dist\直播工具箱_测试版.exe
pause
endlocal
exit /b 0

:build_error
echo [ERROR] Build failed.
pause
endlocal
exit /b 1
