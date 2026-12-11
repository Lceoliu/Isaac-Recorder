@echo off
setlocal
chcp 65001 >nul
if "%~1"=="" (
 echo Close the isolated game first. Drag its unfinished session folder here.
 pause
 exit /b 2
)
"%~dp0runtime\python.exe" -X utf8 -B -m player --recover "%~f1"
if errorlevel 1 pause

