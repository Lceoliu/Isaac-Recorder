@echo off
setlocal
chcp 65001 >nul
"%~dp0runtime\python.exe" -X utf8 -B -m player --replay %*
set "rc=%errorlevel%"
if not defined IRR_NONINTERACTIVE pause
exit /b %rc%
