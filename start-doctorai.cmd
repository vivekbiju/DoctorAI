@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Project virtual environment missing. Follow the README setup once.
    pause
    exit /b 1
)
if not exist ".env" (
    copy ".env.example" ".env" >nul
    if errorlevel 1 (
        echo Could not create .env. Check the project folder.
        pause
        exit /b 1
    )
    echo Created .env. Open it in Cursor and enter your local API key, if needed.
    echo Then double-click start-doctorai.cmd again.
    pause
    exit /b 0
)
".venv\Scripts\python.exe" -m app.local_run
if errorlevel 1 (
    echo DoctorAI could not start. Check the error above and the README.
    pause
    exit /b 1
)
