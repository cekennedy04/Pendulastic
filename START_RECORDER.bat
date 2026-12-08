@echo off
REM Pendulastic sync recorder (phone IMU + OptiTrack/Motive + camera).
REM First run: creates a Python environment next to the app and installs its
REM packages (needs Python 3.11-3.13 and internet once, ~10 min). Later runs start at once.
REM The install is only marked done (.venv\INSTALL_OK) once every package installed,
REM so an interrupted or failed install is simply retried on the next run.
REM Works from a clone of the repository (this file beside pendulastic_app.py) and from a
REM USB copy (this file one folder above the app, which is in a Pendulastic folder).
if exist "%~dp0pendulastic_app.py" (cd /d "%~dp0") else (cd /d "%~dp0Pendulastic")
if not exist "pendulastic_app.py" (
    echo [ERROR] pendulastic_app.py was not found beside this file or in a Pendulastic folder next to it.
    pause
    exit /b 1
)

if exist ".venv\INSTALL_OK" goto run
REM An environment that already works (a developer's own .venv) is used as it is, never rebuilt.
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -c "import numpy, scipy, pandas, cv2, mediapipe" >nul 2>nul && goto run
)

set "PY="
where py >nul 2>nul && py -3.12 -c "1" >nul 2>nul && set "PY=py -3.12"
if not defined PY where py >nul 2>nul && py -3.13 -c "1" >nul 2>nul && set "PY=py -3.13"
if not defined PY where py >nul 2>nul && py -3.11 -c "1" >nul 2>nul && set "PY=py -3.11"
if not defined PY where python >nul 2>nul && python -c "import sys; sys.exit(0 if (3,11)<=sys.version_info[:2]<=(3,13) else 1)" >nul 2>nul && set "PY=python"
if not defined PY (
    echo [ERROR] Python 3.11, 3.12 or 3.13 is not installed.
    echo Install Python 3.12 from python.org ^(tick "Add python.exe to PATH"^), close this window, then run this again.
    pause
    exit /b 1
)
echo Using: %PY%
%PY% --version

if exist ".venv" (
    echo An earlier install did not finish. Starting it again from scratch...
    rmdir /s /q ".venv"
)
echo First run: creating the environment and installing packages ^(needs internet, about 10 min^)...
%PY% -m venv .venv || goto fail
".venv\Scripts\python.exe" -m pip install --upgrade pip || goto fail
".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto fail
".venv\Scripts\python.exe" -c "import numpy, scipy, pandas, cv2, mediapipe" || goto fail
echo ok> ".venv\INSTALL_OK"
echo Install finished.

:run
".venv\Scripts\python.exe" pendulastic_app.py
if errorlevel 1 goto fail
exit /b 0

:fail
echo.
echo [The recorder stopped with an error - see the message above.]
echo If the error was during the install: check the internet connection and run this again.
pause
exit /b 1
