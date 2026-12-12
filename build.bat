@echo off
REM ===================================================================
REM  Build Sijil.exe into dist\
REM  The icon comes from sijil\web\icon.ico - regenerate it with
REM  "uv run python tools\make_icon.py" if the mark ever changes.
REM ===================================================================
setlocal
cd /d "%~dp0"

where uv >nul 2>nul
if errorlevel 1 (
    echo [Sijil] "uv" was not found on PATH.
    pause
    exit /b 1
)

echo [Sijil] Regenerating the icon...
uv run python tools\make_icon.py || goto :failed

echo [Sijil] Building the frontend...
pushd frontend
if not exist node_modules call npm install || goto :failed_pop
call npm run build || goto :failed_pop
popd

echo [Sijil] Building the executable ^(this takes a couple of minutes^)...
uv run --with pyinstaller pyinstaller sijil.spec --noconfirm || goto :failed

echo.
echo [Sijil] Done - dist\Sijil.exe and dist\SijilMCP.exe ^(keep them together^)
pause
exit /b 0

:failed_pop
popd
:failed
echo.
echo [Sijil] Build failed. Full output is above.
pause
exit /b 1
