@echo off
cd /d "%~dp0"
echo [1/2] compiling...
if not exist out mkdir out
javac -encoding UTF-8 -d out src\banana\api\*.java
if errorlevel 1 (
  echo.
  echo [FAILED] compile error, check the messages above
  pause
  exit /b 1
)
echo [OK] compiled to out\
echo.
echo [2/2] starting server on http://127.0.0.1:8081
echo       (python backend is expected on http://127.0.0.1:8000)
echo       press Ctrl+C to stop
echo.
java -cp out banana.api.Main
pause
