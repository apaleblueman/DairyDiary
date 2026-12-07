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
    set "FAILED_STEP=creating the virtual environment"
    %PYTHON% -m venv .venv
    if errorlevel 1 goto failed
)

echo Installing DairyDiary requirements...
set "FAILED_STEP=installing the requirements with Python's pip module"
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto failed

echo Initializing local data folders...
set "FAILED_STEP=initializing the local data folders"
".venv\Scripts\python.exe" -c "import storage; storage.init_storage()"
if errorlevel 1 goto failed

echo.
echo Setup complete. You only need to run setup_dairydiary.bat once.
echo From now on, double-click run_dairydiary.bat to start DairyDiary.
pause
exit /b 0

:failed
echo.
echo Setup did not complete while %FAILED_STEP%.
echo Review the error above and any Windows security notification for the blocked app name or path.
echo If Device Guard, App Control, or Smart App Control blocked an executable in .venv\Scripts,
echo do not disable the protection. Ask the device administrator to approve the official Python
echo executable and this project's virtual environment, then run setup_dairydiary.bat again.
echo If .venv\Scripts\python.exe itself was blocked, this setup cannot continue until it is approved.
pause
exit /b 1
