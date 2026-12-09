@echo off
setlocal
set "SCRIPT=%~dp0teleprompter.py"

if exist "%~dp0.venv\Scripts\pythonw.exe" (
    start "" "%~dp0.venv\Scripts\pythonw.exe" "%SCRIPT%" %*
    exit /b 0
)

where pyw >nul 2>&1
if %errorlevel%==0 (
    start "" pyw -3.11 "%SCRIPT%" %*
    exit /b 0
)

where pythonw >nul 2>&1
if %errorlevel%==0 (
    start "" pythonw "%SCRIPT%" %*
    exit /b 0
)

echo Python 3.11+ with pythonw.exe was not found.
echo Install Python from https://www.python.org/downloads/ and try again.
pause
exit /b 1
