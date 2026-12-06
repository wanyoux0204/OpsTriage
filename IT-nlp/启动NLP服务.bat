@echo off
setlocal
cd /d "%~dp0"
set "PYTHONHOME=%~dp0runtime"
set "PYTHONPATH=%~dp0"
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "PORT=%~1"
if "%PORT%"=="" set "PORT=8002"

if not exist "%~dp0runtime\python.exe" (
    echo [ERROR] runtime\python.exe not found. Please extract the whole package.
    pause
    exit /b 1
)

echo.
echo NLP Service starting on port %PORT%
echo Swagger: http://127.0.0.1:%PORT%/docs
echo Press Ctrl+C to stop.
echo.
"%~dp0runtime\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port %PORT%
echo.
echo Service stopped.
pause