@echo off
cd /d %~dp0
echo ========================================================
echo   EDITH TRIP MANAGER (Pure Monochrome Edition)
echo ========================================================
echo.

if not exist .env (
    echo [.env] Creating local configuration from .env.example...
    copy .env.example .env >nul
)

echo Starting EDITH Trip Manager Server on port 8000...
echo Both Backend API and Frontend are served on http://127.0.0.1:8000
echo.

start "EDITH Server" cmd /k "python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload"

echo Waiting for server to initialize...
ping 127.0.0.1 -n 3 >nul

echo Opening browser at http://127.0.0.1:8000 ...
start http://127.0.0.1:8000

echo.
echo Application running at http://127.0.0.1:8000
echo Keep the console window open while using the application.
