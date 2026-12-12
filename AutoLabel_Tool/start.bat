@echo off
cd /d "%~dp0"
setlocal EnableDelayedExpansion

echo AutoLabel Tool

set "PY=%BANANA_PY%"
if not defined PY (
    where python >nul 2>nul
    if not errorlevel 1 (
        python -c "import tkinter,PIL,yaml" >nul 2>nul
        if not errorlevel 1 set "PY=python"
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
    echo No Python with tkinter/PIL/yaml found.
    echo Set BANANA_PY=path\to\python.exe
    pause
    exit /b 1
)
echo Using: %PY%
"%PY%" app.py
if errorlevel 1 pause
