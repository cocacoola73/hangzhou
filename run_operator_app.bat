@echo off
setlocal
set PYTHON_EXE=C:\Users\Joshua\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe
set BASE_URL=http://127.0.0.1:8765
cd /d "%~dp0"
set LOG_FILE=%~dp0logs\launcher.log
if not exist "%~dp0logs" mkdir "%~dp0logs"
echo ITDA Hangzhou Operator App
echo.
echo [%date% %time%] Launcher started > "%LOG_FILE%"
curl -s -m 2 "%BASE_URL%/api/display" >nul 2>&1
if %ERRORLEVEL%==0 (
  echo Operator app is already running.
  echo Opening control and kiosk screens...
  start "" "%BASE_URL%/"
  ping 127.0.0.1 -n 2 >nul
  start "" "%BASE_URL%/display"
  exit /b 0
)
if not exist "%PYTHON_EXE%" (
  echo Python runtime was not found:
  echo %PYTHON_EXE%
  echo [%date% %time%] Python runtime was not found: %PYTHON_EXE% >> "%LOG_FILE%"
  echo.
  pause
  exit /b 1
)
"%PYTHON_EXE%" app.py >> "%LOG_FILE%" 2>&1
set EXIT_CODE=%ERRORLEVEL%
echo.
echo The app stopped or failed to start.
echo Exit code: %EXIT_CODE%
echo Log file: %LOG_FILE%
echo [%date% %time%] App stopped with exit code %EXIT_CODE% >> "%LOG_FILE%"
pause
