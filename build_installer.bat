@echo off
setlocal EnableExtensions
cd /d "%~dp0"

if not defined INNO_SETUP_DIR set "INNO_SETUP_DIR=%~dp0..\..\tools\InnoSetup"
set "ISCC=%INNO_SETUP_DIR%\ISCC.exe"
set "OUT_DIR=%~dp0dist_installer"
set "SKIP_BUILD=0"
if /I "%~1"=="nopyi" set "SKIP_BUILD=1"

if not exist "%ISCC%" (
    echo [ERROR] Inno Setup compiler not found: %ISCC%
    echo         Set INNO_SETUP_DIR to the Inno Setup directory containing ISCC.exe.
    exit /b 1
)

if "%SKIP_BUILD%"=="1" (
    if not exist "%~dp0dist_pkg\RealTimeTranslate\RealTimeTranslate.exe" (
        echo [ERROR] dist_pkg\RealTimeTranslate not found. Run build.bat first.
        exit /b 1
    )
    echo [1/3] Using existing dist_pkg
) else (
    echo [1/3] Building application with build.bat...
    set "NO_PAUSE=1"
    call "%~dp0build.bat"
    if errorlevel 1 (
        echo [ERROR] Application build failed.
        exit /b 1
    )
)

set "APP_VERSION="
for /f "tokens=2 delims==" %%a in ('findstr /r /c:"^APP_VERSION = " "%~dp0utils\constants.py"') do set "APP_VERSION=%%a"
if defined APP_VERSION set "APP_VERSION=%APP_VERSION: =%"
if defined APP_VERSION set "APP_VERSION=%APP_VERSION:"=%"
if not defined APP_VERSION set "APP_VERSION=1.0.0"

if exist "%OUT_DIR%" (
    rmdir /s /q "%OUT_DIR%" 2>nul
    if exist "%OUT_DIR%" (
        echo [ERROR] Failed to clear output directory: %OUT_DIR%
        echo         Close any running installer and try again.
        exit /b 1
    )
)
if not exist "%OUT_DIR%" mkdir "%OUT_DIR%"

echo [2/3] Building main installer...
"%ISCC%" /DAppVersion=%APP_VERSION% "%~dp0installer\RealTimeTranslate.iss"
if errorlevel 1 (
    echo [ERROR] Main installer compilation failed.
    exit /b 1
)

if exist "%~dp0plugins\local_translator\model\model.bin" (
    echo [3/3] Building optional local model installer...
    "%ISCC%" /DAppVersion=%APP_VERSION% "%~dp0installer\RealTimeTranslateModel.iss"
    if errorlevel 1 (
        echo [ERROR] Model installer compilation failed.
        exit /b 1
    )
) else (
    echo [3/3] Local model not found; skipping model installer.
)

rem Outputs can inherit a Low integrity label from the workspace (sandbox),
rem which makes the installers fail with access denied when creating TEMP files.
echo [Integrity] Normalizing installer integrity...
icacls "%OUT_DIR%" /setintegritylevel Medium /T /C >nul 2>&1
for %%f in ("%OUT_DIR%\*.exe") do icacls "%%f" /setintegritylevel Medium >nul 2>&1
echo       Done.

echo.
echo Build complete. Output directory:
echo   %OUT_DIR%
dir /b "%OUT_DIR%\*.exe" 2>nul
exit /b 0
