@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo DairyDiary is not set up yet. Run setup_dairydiary.bat first.
    pause
    exit /b 1
)

start "" cmd /c "timeout /t 2 /nobreak >nul && start http://127.0.0.1:5000"
".venv\Scripts\python.exe" app.py
pause
