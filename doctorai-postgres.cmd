@echo off
setlocal
cd /d "%~dp0"
set "DC=docker compose -f compose.yaml -f compose.live.yaml -f compose.postgres.yaml -f compose.recovery.yaml"
if not exist ".env" (
    echo Missing .env. Follow the PostgreSQL setup in README first.
    pause
    exit /b 1
)
docker compose version >nul 2>&1
if errorlevel 1 (
    echo Docker Compose unavailable. Start Docker Desktop and retry.
    pause
    exit /b 1
)
:menu
echo.
echo DoctorAI - PostgreSQL and Gemini local workspace
echo 1. Start or rebuild DoctorAI
echo 2. Running service status
echo 3. Stop DoctorAI app only
echo 4. Create backup and verify isolated restore
echo 5. Verify latest backup
echo 6. List backups
echo 7. View recent application logs
echo 8. Restore latest backup to NEW database
echo 9. Exit
choice /c 123456789 /n /m "Choose an action: "
if errorlevel 9 exit /b 0
if errorlevel 8 goto recover
if errorlevel 7 goto logs
if errorlevel 6 goto list
if errorlevel 5 goto verify
if errorlevel 4 goto backup
if errorlevel 3 goto stop
if errorlevel 2 goto status
if errorlevel 1 goto start
goto menu
:start
%DC% up --build -d --wait
if errorlevel 1 goto failed
echo Open DoctorAI at your existing local port.
goto done
:status
%DC% ps
if errorlevel 1 goto failed
goto done
:stop
%DC% stop doctorai
if errorlevel 1 goto failed
goto done
:backup
%DC% run --rm recovery backup
if errorlevel 1 goto failed
goto done
:verify
%DC% run --rm recovery verify latest
if errorlevel 1 goto failed
goto done
:list
%DC% run --rm recovery list
if errorlevel 1 goto failed
goto done
:logs
%DC% logs --tail 100 doctorai
if errorlevel 1 goto failed
goto done
:recover
echo This creates a new recovery database without altering or switching your live database.
echo It leaves a new database in the PostgreSQL volume. See README for manual cutover.
choice /c YN /n /m "Create and keep an isolated database [Y/N]? "
if errorlevel 2 goto menu
%DC% run --rm recovery restore latest
if errorlevel 1 goto failed
goto done
:failed
echo Action failed. Review the message above; your existing data is not automatically removed.
:done
pause
goto menu
