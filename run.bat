@echo off
REM ===================================================================
REM  Sijil launcher
REM  Creates the virtual environment on first run, then starts the app.
REM ===================================================================
setlocal
cd /d "%~dp0"

where uv >nul 2>nul
if errorlevel 1 (
    echo [Sijil] "uv" was not found on PATH.
    echo         Install it from https://docs.astral.sh/uv/ and run this again.
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo [Sijil] First run - creating the virtual environment...
    uv sync
    if errorlevel 1 (
        echo [Sijil] Dependency install failed.
        pause
        exit /b 1
    )
)

REM The frontend (frontend\, Svelte + Vite) is built into sijil\web\dist,
REM which the server serves. Built here when it is missing; after changing
REM frontend\, run "npm run build" in it (or delete sijil\web\dist).
where npm >nul 2>nul
if errorlevel 1 (
    if not exist "sijil\web\dist\index.html" (
        echo [Sijil] The frontend is not built and npm was not found. Install Node.js.
        pause
        exit /b 1
    )
) else (
    if not exist "frontend\node_modules" (
        echo [Sijil] Installing the frontend's packages...
        pushd frontend && call npm install && popd
    )
    if not exist "sijil\web\dist\index.html" (
        echo [Sijil] Building the frontend...
        pushd frontend && call npm run build && popd
    )
)

echo [Sijil] Starting...
".venv\Scripts\python.exe" main.py %*
if errorlevel 1 (
    echo.
    echo [Sijil] Exited with an error. Full output is above.
    pause
)
endlocal
