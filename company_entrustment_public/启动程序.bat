@echo off
title Enterprise AI Decision Assistant
cd /d "%~dp0"

echo ============================================
echo   Enterprise AI Decision Assistant
echo   Starting... please wait
echo ============================================

rem If the program is already running, just open the browser
powershell -NoProfile -Command "try { $r = Invoke-WebRequest -Uri 'http://127.0.0.1:5000/auth/login' -UseBasicParsing -TimeoutSec 2; exit 0 } catch { exit 1 }" >nul 2>nul
if not errorlevel 1 (
  echo The program is already running. Opening browser...
  start "" http://127.0.0.1:5000
  pause
  exit /b 0
)

rem Check Python
where python >nul 2>nul
if errorlevel 1 (
  echo [ERROR] Python not found.
  echo Please install Python 3.8 or newer from https://www.python.org/downloads/
  echo and check "Add Python to PATH" during installation. Then run this file again.
  pause
  exit /b 1
)

rem Install dependencies on first run
python -c "import flask, requests" >nul 2>nul
if errorlevel 1 (
  echo First run: installing required components, please wait...
  python -m pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
  if errorlevel 1 (
    echo [ERROR] Component installation failed. Please check your network and try again.
    pause
    exit /b 1
  )
)

rem Open browser after 4 seconds (in background)
start "" /b powershell -NoProfile -WindowStyle Hidden -Command "Start-Sleep -Seconds 4; Start-Process 'http://127.0.0.1:5000'"

echo Server is running.
echo   Boss opens in browser:  http://127.0.0.1:5000
echo   Staff phones: connect to the same WiFi, then open the LAN address shown below.
echo   Close this window to stop the program.
echo.

python run.py

echo.
echo Program stopped.
pause
