@echo off
setlocal
chcp 65001 >nul
if "%~1"=="" (
 echo Drag a run-*.jsonl.zst file onto View Recording.cmd.
 pause
 exit /b 2
)
"%~dp0runtime\python.exe" -X utf8 -B -m run_viewer "%~f1"
if errorlevel 1 pause

