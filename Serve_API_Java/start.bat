@echo off
cd /d "%~dp0"
if not exist out\banana\api\Main.class (
  echo not compiled yet, run build+start.bat first
  pause
  exit /b 1
)
echo starting on http://127.0.0.1:8081  ^(Ctrl+C to stop^)
java -cp out banana.api.Main
pause
