@echo off
setlocal
cd /d "%~dp0"
if defined REPORT_NONINTERACTIVE set "SKIP_FINAL_PAUSE=1"
set "REPORT_NONINTERACTIVE=1"
call run-report.cmd -Replay
if errorlevel 1 goto finish
call run-report.cmd -AmideReview
:finish
set "EXIT_CODE=%errorlevel%"
if not defined SKIP_FINAL_PAUSE pause
exit /b %EXIT_CODE%
