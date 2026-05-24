@echo off
:: ============================================================
:: install.bat  --  installs the app (online or offline)
::
:: Online machine  : downloads any missing assets automatically.
:: Offline server  : expects offline_packages\ already present
::                   (copy from a machine where download.bat ran).
:: ============================================================
setlocal
set "ROOT=%~dp0"
set "WHEELS=%ROOT%offline_packages\wheel"
set "STATIC=%ROOT%offline_packages\static"
set "VENDOR=%ROOT%static\vendor"

echo ============================================================
echo  eta_app -- Installer
echo ============================================================
echo.

:: Create static staging directories if they don't exist yet
if not exist "%STATIC%\bootstrap" mkdir "%STATIC%\bootstrap"
if not exist "%STATIC%\chartjs"   mkdir "%STATIC%\chartjs"

:: ── Ensure static files are present (download if missing) ────

if not exist "%STATIC%\bootstrap\bootstrap.min.css" (
    echo Downloading bootstrap.min.css...
    curl -L -f -sS -o "%STATIC%\bootstrap\bootstrap.min.css" "https://cdn.jsdelivr.net/npm/bootstrap@5.3.3/dist/css/bootstrap.min.css"
)
if not exist "%STATIC%\bootstrap\bootstrap.min.css" goto :no_internet

if not exist "%STATIC%\bootstrap\bootstrap.bundle.min.js" (
    echo Downloading bootstrap.bundle.min.js...
    curl -L -f -sS -o "%STATIC%\bootstrap\bootstrap.bundle.min.js" "https://cdn.jsdelivr.net/npm/bootstrap@5.3.3/dist/js/bootstrap.bundle.min.js"
)
if not exist "%STATIC%\bootstrap\bootstrap.bundle.min.js" goto :no_internet

if not exist "%STATIC%\chartjs\chart.umd.min.js" (
    echo Downloading chart.umd.min.js...
    curl -L -f -sS -o "%STATIC%\chartjs\chart.umd.min.js" "https://cdn.jsdelivr.net/npm/chart.js@4.4.3/dist/chart.umd.min.js"
)
if not exist "%STATIC%\chartjs\chart.umd.min.js" goto :no_internet

:: ── Ensure Python wheels are present (download if missing) ───
if not exist "%WHEELS%" (
    echo Downloading Python wheels...
    python -m pip download -r "%ROOT%requirements.txt" -d "%WHEELS%"
    if errorlevel 1 goto :no_internet
    echo.
)

:: ── [1/2] Install Python packages ────────────────────────────
echo [1/2] Installing Python packages...
python -m pip install --no-index --find-links "%WHEELS%" setuptools wheel
if errorlevel 1 ( echo FAILED to install build tools & pause & exit /b 1 )
python -m pip install --no-index --no-build-isolation --find-links "%WHEELS%" -r "%ROOT%requirements.txt"
if errorlevel 1 ( echo FAILED & pause & exit /b 1 )
echo.

:: ── [2/2] Copy static files to static\vendor\ ────────────────
echo [2/2] Copying static assets to static\vendor\...
if not exist "%VENDOR%\bootstrap" mkdir "%VENDOR%\bootstrap"
if not exist "%VENDOR%\chartjs"   mkdir "%VENDOR%\chartjs"

copy /Y "%STATIC%\bootstrap\bootstrap.min.css"        "%VENDOR%\bootstrap\"  >nul
copy /Y "%STATIC%\bootstrap\bootstrap.bundle.min.js"  "%VENDOR%\bootstrap\"  >nul
copy /Y "%STATIC%\chartjs\chart.umd.min.js"           "%VENDOR%\chartjs\"    >nul

echo.
echo ============================================================
echo  Installation complete.
echo.
echo  Start the app:   run.bat
echo  Then open:       http://localhost:5000
echo ============================================================
pause
endlocal
exit /b 0

:no_internet
echo.
echo ERROR: A required file could not be obtained.
echo.
echo   On an offline server: run download.bat on an internet-connected
echo   machine, copy the entire eta_app folder here, then re-run.
echo.
echo   On an online machine: check your internet connection.
pause
endlocal
exit /b 1
