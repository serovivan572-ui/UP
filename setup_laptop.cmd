@echo off
setlocal
cd /d "%~dp0"

if exist ".venv\Scripts\python.exe" goto dependencies
where py.exe >nul 2>nul
if not errorlevel 1 (
    py -3 -m venv .venv
) else (
    where python.exe >nul 2>nul
    if errorlevel 1 (
        echo Python was not found. Install Python 3.10 or newer.
        pause
        exit /b 1
    )
    python -m venv .venv
)
if errorlevel 1 goto failed

:dependencies
for /f %%V in ('".venv\Scripts\python.exe" -c "import sys; print(f'cp{sys.version_info.major}{sys.version_info.minor}')"') do set "PYTAG=%%V"
if exist "wheelhouse\%PYTAG%\*.whl" (
    ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check --no-index --find-links "wheelhouse\%PYTAG%" -r requirements.txt
    if not errorlevel 1 goto database
    echo Local packages do not match this Python. Trying the internet...
)
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto failed

:database
".venv\Scripts\python.exe" portable_setup.py
if errorlevel 1 goto failed
echo.
echo Setup complete. Double-click run_app.cmd to launch the app.
pause
exit /b 0

:failed
echo.
echo Setup did not finish. Resolve the error above, then run this file again.
pause
exit /b 1
