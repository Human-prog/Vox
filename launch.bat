@echo off
setlocal enabledelayedexpansion

rem Project Vox Launcher (1.0.0)
rem Activates venv if present, otherwise runs with system Python.

rem Try virtual environment first
if exist ".venv\Scripts\activate.bat" (
    call .venv\Scripts\activate.bat
)

echo ========================================
echo   Project Vox - Voice Dictation (1.0.0)
echo   Local-first AI voice transcription
echo ========================================
echo.

set PYTHONPATH=src
python -m vox.dictation.ui.dictation_window

if errorlevel 1 (
    echo.
    echo Project Vox exited with an error.
    pause
)
