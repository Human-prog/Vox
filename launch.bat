@echo off
setlocal enabledelayedexpansion

rem Project Vox Launcher (1.0.0)
rem Activates venv if present, otherwise runs with system Python.

rem Enable microphone recording if not already allowed (privacy-safe default: disabled)
python scripts\enable_microphone.py >nul 2>&1

call .venv\Scripts\activate.bat 2>nul

echo ========================================
echo   Project Vox - Voice Dictation (1.0.0)
echo   Local-first AI voice transcription
echo ========================================
echo.

if errorlevel 1 (
    echo.
    echo Project Vox exited with an error.
    pause
)
