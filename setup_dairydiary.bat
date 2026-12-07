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
set "FAILED_STEP=upgrading pip in the virtual environment"
".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 goto failed
set "FAILED_STEP=installing the requirements"
".venv\Scripts\pip.exe" install -r requirements.txt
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
echo On a managed computer, contact your IT administrator to approve the required Python executable.
pause
exit /b 1
