@echo off
setlocal enabledelayedexpansion

echo ========================================
echo   Project Vox - Consumer Setup (1.0.0)
echo ========================================
echo.

rem Check Python
python --version >nul 2>&1
if errorlevel 1 (
    echo ERROR: Python 3.12+ is not installed or not on PATH.
    echo Please install Python from https://www.python.org/downloads/windows/
    echo and ensure "Add Python to PATH" is checked during installation.
    echo.
    pause
    exit /b 1
)

rem Check Python version
python -c "import sys; sys.exit(0 if sys.version_info >= (3,12) else 1)" >nul 2>&1
if errorlevel 1 (
    echo ERROR: Python 3.12 or newer is required.
    echo.
    pause
    exit /b 1
)

echo [1/5] Creating virtual environment...
python -m venv .venv >nul 2>&1
if errorlevel 1 (
    echo WARNING: Could not create virtual environment; proceeding with system Python.
)

rem Activate virtual environment
if exist ".venv\Scripts\activate.bat" (
    call .venv\Scripts\activate.bat
    echo   Virtual environment activated.
)

echo [2/5] Installing Python dependencies...
pip install --upgrade pip >nul 2>&1
pip install -r requirements.txt
if errorlevel 1 (
    echo ERROR: Failed to install Python dependencies.
    echo.
    pause
    exit /b 1
)
echo   Dependencies installed.

echo [3/5] Verifying Project Vox package...
PYTHONPATH=src python -c "import vox; print('   Version:', vox.__version__); print('   Phase:', vox.__phase__)" >nul 2>&1
if errorlevel 1 (
    echo WARNING: Package import check failed (may run standalone without venv).
)

echo [4/5] Creating shortcuts...
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$WshShell = New-Object -comObject WScript.Shell;" ^
  "$Shortcut = $WshShell.CreateShortcut(\"$env:USERPROFILE\Desktop\Project Vox.lnk\");" ^
  "$Shortcut.TargetPath = \"%~dp0launch.bat\";" ^
  "$Shortcut.WorkingDirectory = \"%~dp0\";" ^
  "$Shortcut.IconLocation = \"%~dp0icon.ico\";" ^
  "$Shortcut.Description = 'Project Vox - Local Voice Dictation';" ^
  "$Shortcut.Save()" >nul 2>&1
if errorlevel 1 (
    echo WARNING: Could not create desktop shortcut. You can run launch.bat directly.
) else (
    echo   Desktop shortcut created: Project Vox.lnk
)

echo [5/5] Setup complete.
echo.
echo You can now run Project Vox by double-clicking "Project Vox.lnk" on your desktop,
echo or by running: launch.bat
echo.
echo First launch will start the setup wizard to configure your microphone,
echo privacy settings, and download the ASR model.
echo.
pause
