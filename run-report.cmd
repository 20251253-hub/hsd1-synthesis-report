@echo off
setlocal
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0skill\synthesis-report\scripts\bootstrap.ps1" %*
set "REPORT_EXIT=%ERRORLEVEL%"
if not "%REPORT_EXIT%"=="0" echo Report generation failed with exit code %REPORT_EXIT%.
if not defined REPORT_NONINTERACTIVE pause
exit /b %REPORT_EXIT%
