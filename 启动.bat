@echo off
cd /d "%~dp0"
setlocal

set "PY=C:/Users/j/.conda/envs/Fruit_env/python.exe"
if not exist "%PY%" set "PY=python"

if "%~1"=="check" goto :check
if "%~1"=="" goto :label
if "%~1"=="1" goto :label
if "%~1"=="2" goto :board
if "%~1"=="3" goto :api
if "%~1"=="4" goto :javaapi
if "%~1"=="5" goto :audit

echo Usage: start.bat [1^|2^|3^|4^|5^|check]
echo   1   AutoLabel GUI (default)
echo   2   data dashboard in browser
echo   3   Python inference API on 8000
echo   4   Java inference API on 8081
echo   5   annotation quality check
pause
exit /b 1

:label
cd /d "%~dp0AutoLabel_Tool"
echo Starting AutoLabel Tool
"%PY%" app.py
goto :end

:board
echo Open dashboard HTML under the analysis folder, or pick option 1 for the labeling GUI.
echo README lists the exact dashboard path.
goto :end

:api
cd /d "%~dp0Serve_API"
echo Python inference API: http://127.0.0.1:8000
"%PY%" main.py
goto :end

:javaapi
call "%~dp0Serve_API_Java\build+start.bat"
goto :end

:audit
"%PY%" "%~dp0label_audit.py" "%~dp0Banana_Ripeness\dataset" --max-area 0.92
goto :end

:check
"%PY%" --version
if exist "%~dp0AutoLabel_Tool\app.py" echo AutoLabel: ready
if exist "%~dp0Serve_API\main.py" echo Python API: ready
if exist "%~dp0Serve_API_Java\build+start.bat" echo Java API: ready
if exist "%~dp0label_audit.py" echo Dashboard: see README
pause
exit /b 0

:end
pause
