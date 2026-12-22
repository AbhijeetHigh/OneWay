@echo off
setlocal
cd /d "%~dp0"

rem Load KEY=value lines from .env (no spaces around =, no quotes). RIDE_KEY is required.
if exist .env for /f "usebackq eol=# tokens=1,* delims==" %%a in (".env") do set "%%a=%%b"
if not defined RIDE_KEY (
    echo RIDE_KEY is not set. Add a line RIDE_KEY=your-long-random-key to .env
    pause
    exit /b 1
)

if not exist ".venv\Scripts\activate.bat" (
    echo .venv not found. Create it and install requirements.txt first.
    pause
    exit /b 1
)

rem Server listens on this PC only. Tailscale Funnel is the way in from outside.
rem One-time setup, already persistent after that: tailscale funnel --bg 8000
call .venv\Scripts\activate.bat
uvicorn main:app --host 127.0.0.1 --port 8000
pause
