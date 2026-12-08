@echo off
setlocal

cd /d "%~dp0\.."

where pyinstaller >nul 2>nul
if %errorlevel% neq 0 (
    echo Error: PyInstaller not found. Install it with: pip install pyinstaller
    exit /b 1
)

pyinstaller ^
  --noconfirm ^
  --clean ^
  --onefile ^
  --windowed ^
  --name LabPrepare-windows ^
  app.py

if %errorlevel% neq 0 exit /b %errorlevel%

echo Windows build ready: %cd%\dist\LabPrepare-windows.exe
endlocal
