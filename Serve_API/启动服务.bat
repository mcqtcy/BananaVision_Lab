@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ============================================
echo   香蕉成熟度检测 API  http://127.0.0.1:8000
echo ============================================
set PYTHONPATH=D:\Pythonproject\_pylibs
"C:\Users\j\.conda\envs\Fruit_env\python.exe" main.py
pause
