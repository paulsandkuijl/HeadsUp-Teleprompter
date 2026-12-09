@echo off
setlocal
set "SCRIPT=%~dp0teleprompter.py"

rem Prefer a project-local virtual environment with Python 3.11+.
if exist "%~dp0.venv\Scripts\python.exe" (
    "%~dp0.venv\Scripts\python.exe" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>&1
    if not errorlevel 1 (
        if exist "%~dp0.venv\Scripts\pythonw.exe" (
            start "" "%~dp0.venv\Scripts\pythonw.exe" "%SCRIPT%" %*
            exit /b 0
        )
    )
)

rem Use the py launcher only after confirming it has Python 3.11+.
where py >nul 2>&1
if not errorlevel 1 (
    py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>&1
    if not errorlevel 1 (
        where pyw >nul 2>&1
        if not errorlevel 1 (
            start "" pyw -3 "%SCRIPT%" %*
            exit /b 0
        )
    )
)

rem Fall back to a python.exe on PATH whose own folder has pythonw.exe.
where python >nul 2>&1
if not errorlevel 1 (
    python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>&1
    if not errorlevel 1 (
        for /f "delims=" %%P in ('python -c "import sys; print(sys.executable)"') do (
            if exist "%%~dpPpythonw.exe" (
                start "" "%%~dpPpythonw.exe" "%SCRIPT%" %*
                exit /b 0
            )
        )
    )
)

echo Python 3.11 or newer with pythonw.exe was not found.
echo Install Python from https://www.python.org/downloads/ and try again.
pause
exit /b 1
