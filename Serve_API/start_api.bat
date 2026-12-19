@echo off
cd /d "%~dp0"
setlocal EnableDelayedExpansion

echo Banana inference API: http://127.0.0.1:8000

rem Third-party libs (fastapi/numpy/PIL) may live in a shared folder.
rem Override with BANANA_PYLIBS if they are not on the default Python path.
if defined BANANA_PYLIBS set "PYTHONPATH=%BANANA_PYLIBS%;%PYTHONPATH%"

set "PY=%BANANA_PY%"
if not defined PY (
    where python >nul 2>nul
    if not errorlevel 1 (
        python -c "import fastapi,uvicorn,numpy,PIL,onnxruntime" >nul 2>nul
        if not errorlevel 1 set "PY=python"
    )
)
if not defined PY (
    for /d %%D in ("%USERPROFILE%\.conda\envs\*" "%LOCALAPPDATA%\miniconda3\envs\*" "%LOCALAPPDATA%\anaconda3\envs\*") do (
        if not defined PY (
            if exist "%%D\python.exe" (
                "%%D\python.exe" -c "import fastapi,uvicorn,numpy,PIL,onnxruntime" >nul 2>nul
                if not errorlevel 1 set "PY=%%D\python.exe"
            )
        )
    )
)
if not defined PY (
    echo No Python with fastapi/uvicorn/numpy/PIL/onnxruntime found.
    echo Set BANANA_PY=path\to\python.exe and BANANA_PYLIBS=folder\with\libs
    pause
    exit /b 1
)
echo Using: %PY%
"%PY%" main.py
pause
