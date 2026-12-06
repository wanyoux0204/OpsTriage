@echo off
setlocal
cd /d "%~dp0"

rem Starting the MySQL service needs admin rights.
rem If MySQL is already listening on 3306, run without UAC.

set "NEED_ADMIN=0"
net session >nul 2>&1
if errorlevel 1 (
    powershell -NoProfile -Command "try{$c=New-Object Net.Sockets.TcpClient;$c.Connect('127.0.0.1',3306);$c.Close();exit 0}catch{exit 1}" >nul 2>&1
    if errorlevel 1 set "NEED_ADMIN=1"
)

if "%NEED_ADMIN%"=="1" (
    echo MySQL is not running. Requesting administrator privileges...
    powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b
)

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\start.ps1" %*
if errorlevel 1 pause
