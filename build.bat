@echo off
cd /d "%~dp0"

echo ============================================
echo  RealTimeTranslate Build Script
echo ============================================
echo.

set "VENV=D:\WorkSpace\tools\python-venv\Scripts"
set "TESSERACT_SRC=D:\WorkSpace\tools\tesseract"
set "DIST_DIR=dist_pkg\RealTimeTranslate"

if not exist "%VENV%\python.exe" (
    echo [ERROR] Python virtualenv not found: %VENV%
    pause
    exit /b 1
)

echo [1/3] Cleaning old build...
if exist build rmdir /s /q build
if exist dist_pkg rmdir /s /q dist_pkg
echo       Done.
echo.

echo [2/3] Building with PyInstaller (this may take 1-2 minutes)...
call "%VENV%\python.exe" -m PyInstaller --noconfirm --distpath dist_pkg main.spec
if %ERRORLEVEL% neq 0 (
    echo.
    echo [ERROR] Build failed!
    pause
    exit /b %ERRORLEVEL%
)
echo       Done.
echo.

echo [3/3] Copying Tesseract runtime...
if not exist "%DIST_DIR%" mkdir "%DIST_DIR%"
mkdir "%DIST_DIR%\tesseract"
copy /Y "%TESSERACT_SRC%\tesseract.exe" "%DIST_DIR%\tesseract\" >nul 2>&1
copy /Y "%TESSERACT_SRC%\*.dll" "%DIST_DIR%\tesseract\" >nul 2>&1
mkdir "%DIST_DIR%\tesseract\tessdata"
copy /Y "%TESSERACT_SRC%\tessdata\eng.traineddata" "%DIST_DIR%\tesseract\tessdata\" >nul 2>&1
copy /Y "%TESSERACT_SRC%\tessdata\chi_sim.traineddata" "%DIST_DIR%\tesseract\tessdata\" >nul 2>&1
echo       Done.
echo.

echo ============================================
echo  Build complete!
echo  Output: %CD%\%DIST_DIR%
echo ============================================
pause
exit /b 0
