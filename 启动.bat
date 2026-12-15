@echo off
cd /d "%~dp0"
setlocal EnableDelayedExpansion

if "%~1"=="check" goto :check
if "%~1"=="" goto :label
if "%~1"=="1" goto :label
if "%~1"=="2" goto :board
if "%~1"=="3" goto :api
if "%~1"=="4" goto :javaapi
if "%~1"=="5" goto :audit
if "%~1"=="6" goto :split

echo Usage: start.bat [1^|2^|3^|4^|5^|6^|check]
echo   1   AutoLabel GUI (default)
echo   2   data dashboard path (open HTML in browser)
echo   3   Python inference API on 8000
echo   4   Java inference API on 8081
echo   5   annotation quality check
echo   6   dataset split audit (leak / pairing)
echo Env override: set BANANA_PY=path\to\python.exe
pause
exit /b 1

:findpy
set "PY="
if defined BANANA_PY (
    if exist "%BANANA_PY%" set "PY=%BANANA_PY%"
    goto :findpy_done
)
rem candidates: plain python, py launcher, then common conda env locations
for %%C in ("python.exe" "py.exe") do (
    if not defined PY (
        where %%C >nul 2>nul
        if not errorlevel 1 (
            "%%~C" -c "import tkinter,PIL,yaml" >nul 2>nul
            if not errorlevel 1 set "PY=%%~C"
        )
    )
)
if not defined PY (
    for /d %%D in ("%USERPROFILE%\.conda\envs\*" "%LOCALAPPDATA%\miniconda3\envs\*" "%LOCALAPPDATA%\anaconda3\envs\*") do (
        if not defined PY (
            if exist "%%D\python.exe" (
                "%%D\python.exe" -c "import tkinter,PIL,yaml" >nul 2>nul
                if not errorlevel 1 set "PY=%%D\python.exe"
            )
        )
    )
)
if not defined PY (
    where python >nul 2>nul
    if not errorlevel 1 set "PY=python"
)
:findpy_done
goto :eof

:label
call :findpy
if not defined PY goto :nopy
cd /d "%~dp0AutoLabel_Tool"
echo Starting AutoLabel Tool with: %PY%
"%PY%" app.py
goto :end

:board
if exist "%~dp0分析\可视化报告.html" (
    start "" "%~dp0分析\可视化报告.html"
) else (
    echo Dashboard HTML not found under analysis folder.
)
goto :end

:api
start "" cmd /c "timeout /t 3 /nobreak >nul && start http://127.0.0.1:8000"
rem inference API has its own deps (fastapi/numpy); delegate to its launcher
call "%~dp0Serve_API\start_api.bat"
goto :end

:javaapi
call "%~dp0Serve_API_Java\build+start.bat"
goto :end

:audit
call :findpy
if not defined PY goto :nopy
"%PY%" "%~dp0tools\label_audit.py" "%~dp0Banana_Ripeness\dataset" --max-area 0.92
goto :end

:split
call :findpy
if not defined PY goto :nopy
"%PY%" "%~dp0tools\split_audit.py" "%~dp0Banana_Ripeness\dataset" --report "%~dp0项目文档\数据集划分审计报告.md"
goto :end

:check
call :findpy
echo Python interpreter: %PY%
if defined PY (
    "%PY%" -c "import sys,tkinter,PIL,yaml;print(sys.version.split()[0],'deps OK')"
)
if exist "%~dp0AutoLabel_Tool\app.py" echo AutoLabel: ready
if exist "%~dp0Serve_API\main.py" echo Python API: ready
if exist "%~dp0Serve_API_Java\build+start.bat" echo Java API: ready
if exist "%~dp0tools\label_audit.py" echo QA tool: ready
pause
exit /b 0

:nopy
echo No Python with tkinter/PIL/yaml found.
echo Install deps into a Python, or set BANANA_PY=path\to\python.exe
pause
exit /b 1

:end
pause
