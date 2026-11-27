@echo off
cd /d "%~dp0"
if not exist build\search_server.exe (
  echo Build not found. Read README.md for build instructions.
  pause
  exit /b 1
)
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts\start_local.ps1
pause
