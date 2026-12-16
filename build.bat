@echo off
set "LOGFILE=%~dp0build_debug.log"
echo [%date% %time%] Build started > "%LOGFILE%"
echo CWD: %CD% >> "%LOGFILE%"
echo dp0: %~dp0 >> "%LOGFILE%"

cd /d "%~dp0"
if errorlevel 1 (
    echo [ERROR] cd /d failed >> "%LOGFILE%"
    if not defined NO_PAUSE pause
    exit /b 1
)

echo ============================================
echo  RealTimeTranslate Build Script
echo ============================================
echo.

if not defined PYTHON_VENV set "PYTHON_VENV=%~dp0..\..\tools\python-venv"
set "VENV=%PYTHON_VENV%\Scripts"
echo PYTHON_VENV=%PYTHON_VENV% >> "%LOGFILE%"
echo VENV=%VENV% >> "%LOGFILE%"

if not defined TESSERACT_SRC set "TESSERACT_SRC=%~dp0..\..\tools\tesseract"
set "DIST_DIR=dist_pkg\RealTimeTranslate"
echo TESSERACT_SRC=%TESSERACT_SRC% >> "%LOGFILE%"

if not exist "%VENV%\python.exe" goto :no_venv
goto :venv_ok

:no_venv
echo [ERROR] Python virtualenv not found: %VENV% >> "%LOGFILE%"
echo [ERROR] Python virtualenv not found: %VENV%
echo   Set PYTHON_VENV env var to your Python virtual environment directory.
    if not defined NO_PAUSE pause
exit /b 1

:venv_ok
echo [OK] python.exe found >> "%LOGFILE%"

if not exist "%TESSERACT_SRC%\tesseract.exe" goto :no_tesseract
goto :tesseract_ok

:no_tesseract
echo [ERROR] Tesseract not found: %TESSERACT_SRC% >> "%LOGFILE%"
echo [ERROR] Tesseract not found: %TESSERACT_SRC%
echo   Set TESSERACT_SRC env var to your tesseract installation directory.
    if not defined NO_PAUSE pause
exit /b 1

:tesseract_ok
echo [OK] tesseract.exe found >> "%LOGFILE%"

echo [1/4] Cleaning old build...
echo [1/4] Cleaning >> "%LOGFILE%"
if exist build rmdir /s /q build >> "%LOGFILE%" 2>&1
if exist dist_pkg rmdir /s /q dist_pkg >> "%LOGFILE%" 2>&1
echo       Done.
echo.

echo [2/4] Building with PyInstaller (this may take 1-2 minutes)...
echo [2/4] PyInstaller >> "%LOGFILE%"
"%VENV%\python.exe" -m PyInstaller --noconfirm --distpath dist_pkg main.spec 1>>"%LOGFILE%" 2>&1
if not %ERRORLEVEL% equ 0 goto :build_failed
echo [OK] PyInstaller done >> "%LOGFILE%"
goto :build_ok

:build_failed
echo [ERROR] PyInstaller failed (exit: %ERRORLEVEL%) >> "%LOGFILE%"
echo.
echo [ERROR] Build failed! Check build_debug.log for details.
    if not defined NO_PAUSE pause
exit /b 1

:build_ok
echo       Done.
echo.

echo [3/4] Copying Tesseract runtime...
echo [3/4] Copy Tesseract >> "%LOGFILE%"
if not exist "%DIST_DIR%" mkdir "%DIST_DIR%" >> "%LOGFILE%" 2>&1
mkdir "%DIST_DIR%\tesseract" >> "%LOGFILE%" 2>&1
copy /Y "%TESSERACT_SRC%\tesseract.exe" "%DIST_DIR%\tesseract\" >> "%LOGFILE%" 2>&1
copy /Y "%TESSERACT_SRC%\*.dll" "%DIST_DIR%\tesseract\" >> "%LOGFILE%" 2>&1
if exist "%TESSERACT_SRC%\tessdata" (
    mkdir "%DIST_DIR%\tesseract\tessdata" >> "%LOGFILE%" 2>&1
    copy /Y "%TESSERACT_SRC%\tessdata\eng.traineddata" "%DIST_DIR%\tesseract\tessdata\" >> "%LOGFILE%" 2>&1
    copy /Y "%TESSERACT_SRC%\tessdata\chi_sim.traineddata" "%DIST_DIR%\tesseract\tessdata\" >> "%LOGFILE%" 2>&1
)
echo [OK] Tesseract copied >> "%LOGFILE%"
echo       Done.
echo.

echo [4/4] Copying plugins...
echo [4/4] Copy plugins >> "%LOGFILE%"
if exist "%~dp0plugins" (
    mkdir "%DIST_DIR%\plugins" 2>nul
    xcopy /E /I /Y "%~dp0plugins\*" "%DIST_DIR%\plugins\" >> "%LOGFILE%" 2>&1
    for /d /r "%DIST_DIR%\plugins" %%d in (__pycache__) do @if exist "%%d" rmdir /s /q "%%d"
) else (
    echo       plugins/ not found, skipping >> "%LOGFILE%"
)
echo       Done.
echo.

rem Files created inside this workspace may inherit a Low integrity label (sandbox).
rem Reset outputs to Medium so the built app and installers can run normally.
echo [Integrity] Normalizing output file integrity...
icacls "%DIST_DIR%" /setintegritylevel Medium /T /C >> "%LOGFILE%" 2>&1
icacls "%DIST_DIR%\RealTimeTranslate.exe" /setintegritylevel Medium >> "%LOGFILE%" 2>&1
echo       Done.
echo.

echo ============================================
echo  Build complete!
echo  Output: %CD%\%DIST_DIR%
echo ============================================
echo [%date% %time%] Build successful >> "%LOGFILE%"
    if not defined NO_PAUSE pause
exit /b 0
