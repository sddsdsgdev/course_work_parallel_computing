@echo off
cd /d "%~dp0"
if not exist build\search_server.exe (
  echo Build not found. Read README.md for build instructions.
  pause
  exit /b 1
)
echo Open http://127.0.0.1:8080 in your browser.
echo Keep this window open. Press Ctrl+C to stop the server.
build\search_server.exe
pause
