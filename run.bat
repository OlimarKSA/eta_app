@echo off
:: ============================================================
:: run.bat  —  start the ANALOG_DONE web app
:: ============================================================
setlocal
set "ROOT=%~dp0"

echo ============================================================
echo  eta_app -- NCC EMS SCADA e-terraarchive Data Analysis
echo  http://localhost:5000
echo  Press Ctrl+C to stop.
echo ============================================================
echo.

cd /d "%ROOT%"
python app.py

pause
endlocal
