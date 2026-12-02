@echo off
title DarkPoint Engine
cd /d "%~dp0"

where pythonw >nul 2>nul
if %errorlevel% equ 0 (
    start "" pythonw "%~dp0DarkPoint_Engine.py"
    exit /b 0
)

where python >nul 2>nul
if %errorlevel% neq 0 (
    echo [ERROR] Python 3.10+ not found. Install Python and add it to PATH.
    pause
    exit /b 1
)

python "%~dp0DarkPoint_Engine.py"
