@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ============================================
echo   AutoLabel Tool · 智能预标注与数据质检平台
echo ============================================
echo.
if exist "C:\Users\j\.conda\envs\Fruit_env\python.exe" (
    echo 使用 Fruit_env 环境启动...
    "C:\Users\j\.conda\envs\Fruit_env\python.exe" app.py
) else (
    echo 未找到 Fruit_env，尝试使用默认 python...
    python app.py
)
if errorlevel 1 pause
