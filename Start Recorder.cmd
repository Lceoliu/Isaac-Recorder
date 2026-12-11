@echo off
setlocal
chcp 65001 >nul
"%~dp0runtime\python.exe" -X utf8 -B -m player %*
set "rc=%errorlevel%"
if not "%rc%"=="0" pause
exit /b %rc%

