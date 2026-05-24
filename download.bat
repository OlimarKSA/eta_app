@echo off
:: ============================================================
:: download.bat  --  run ONCE on any internet-connected machine
:: Safe to re-run: files already present are skipped.
:: ============================================================
setlocal
set "ROOT=%~dp0"
set "WHEELS=%ROOT%offline_packages\wheel"
set "STATIC=%ROOT%offline_packages\static"

echo ============================================================
echo  eta_app -- Dependency Downloader
echo ============================================================
echo.

:: Create all output directories up front
if not exist "%WHEELS%"            mkdir "%WHEELS%"
if not exist "%STATIC%\bootstrap"  mkdir "%STATIC%\bootstrap"
if not exist "%STATIC%\chartjs"    mkdir "%STATIC%\chartjs"

:: ── [1/4] Python wheels ──────────────────────────────────────
echo [1/4] Python wheels...
python -m pip download -r "%ROOT%requirements.txt" setuptools wheel -d "%WHEELS%"
if errorlevel 1 ( echo FAILED & pause & exit /b 1 )
echo.

:: ── [2/4] Bootstrap 5.3.3 CSS ────────────────────────────────
echo [2/4] Bootstrap 5.3.3 CSS...
if not exist "%STATIC%\bootstrap\bootstrap.min.css" curl -L -f -sS -o "%STATIC%\bootstrap\bootstrap.min.css" "https://cdn.jsdelivr.net/npm/bootstrap@5.3.3/dist/css/bootstrap.min.css"
if not exist "%STATIC%\bootstrap\bootstrap.min.css" ( echo FAILED & pause & exit /b 1 )
echo.

:: ── [3/4] Bootstrap 5.3.3 JS ─────────────────────────────────
echo [3/4] Bootstrap 5.3.3 JS...
if not exist "%STATIC%\bootstrap\bootstrap.bundle.min.js" curl -L -f -sS -o "%STATIC%\bootstrap\bootstrap.bundle.min.js" "https://cdn.jsdelivr.net/npm/bootstrap@5.3.3/dist/js/bootstrap.bundle.min.js"
if not exist "%STATIC%\bootstrap\bootstrap.bundle.min.js" ( echo FAILED & pause & exit /b 1 )
echo.

:: ── [4/4] Chart.js 4.4.3 ─────────────────────────────────────
echo [4/4] Chart.js 4.4.3...
if not exist "%STATIC%\chartjs\chart.umd.min.js" curl -L -f -sS -o "%STATIC%\chartjs\chart.umd.min.js" "https://cdn.jsdelivr.net/npm/chart.js@4.4.3/dist/chart.umd.min.js"
if not exist "%STATIC%\chartjs\chart.umd.min.js" ( echo FAILED & pause & exit /b 1 )
echo.

echo ============================================================
echo  All downloads complete.
echo.
echo  offline_packages\wheel\   Python wheels
echo  offline_packages\static\  Bootstrap 5.3.3, Chart.js 4.4.3
echo.
echo  Copy this folder to the offline server, then run install.bat.
echo ============================================================
pause
endlocal
