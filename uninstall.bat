@echo off
setlocal enabledelayedexpansion

echo ========================================
echo   Project Vox - Uninstaller (1.0.0)
echo ========================================
echo.

rem Remove desktop shortcut
if exist "%USERPROFILE%\Desktop\Project Vox.lnk" (
    del "%USERPROFILE%\Desktop\Project Vox.lnk" 2>nul
    echo Removed desktop shortcut.
)

rem Remove virtual environment
if exist ".venv" (
    echo Removing virtual environment...
    rmdir /s /q ".venv" >nul 2>&1
    echo   Virtual environment removed.
)

echo.
echo Project Vox uninstallation complete.
echo Note: Your personal data (settings, dictionary, transcripts) stored in
echo %LOCALAPPDATA%\Project Vox\ is preserved for your privacy.
echo To delete all personal data, run Project Vox and use Admin Console ->
echo Privacy & Data -> Delete All My Data before uninstalling.
echo.
pause
