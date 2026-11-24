@echo off
setlocal
cd /d "%~dp0"

if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" "start.py" %*
    goto finished
)

if exist ".build_venv\Scripts\python.exe" (
    ".build_venv\Scripts\python.exe" "start.py" %*
    goto finished
)

where py >nul 2>nul
if not errorlevel 1 (
    py -3.10 "start.py" %*
    goto finished
)

where python >nul 2>nul
if not errorlevel 1 (
    python "start.py" %*
    goto finished
)

echo Python 3.10 or newer was not found.
echo Install Python and run: python -m pip install -r requirements.txt
pause
exit /b 1

:finished
if errorlevel 1 pause
exit /b %errorlevel%
