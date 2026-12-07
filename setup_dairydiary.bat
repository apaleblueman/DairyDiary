@echo off
setlocal
cd /d "%~dp0"

set "PYTHON=python"
python --version >nul 2>&1
if errorlevel 1 (
    py -3 --version >nul 2>&1
    if errorlevel 1 (
        echo Python 3.10 or newer was not found.
        echo Install Python from https://www.python.org/downloads/ and select "Add Python to PATH".
        pause
        exit /b 1
    )
    set "PYTHON=py -3"
)

if not exist ".venv\Scripts\python.exe" (
    echo Creating the DairyDiary virtual environment...
    %PYTHON% -m venv .venv
    if errorlevel 1 goto failed
)

echo Installing DairyDiary requirements...
".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 goto failed
".venv\Scripts\pip.exe" install -r requirements.txt
if errorlevel 1 goto failed

echo Initializing local data folders...
".venv\Scripts\python.exe" -c "import storage; storage.init_storage()"
if errorlevel 1 goto failed

echo.
echo Setup complete. You only need to run setup_dairydiary.bat once.
echo From now on, double-click run_dairydiary.bat to start DairyDiary.
pause
exit /b 0

:failed
echo Setup did not complete. Check the error above and try again.
pause
exit /b 1
