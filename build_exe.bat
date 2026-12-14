@echo off
setlocal
cd /d "%~dp0"

python -m pip install -r requirements.txt
if errorlevel 1 goto :error

python -m PyInstaller --onefile --windowed --name CRK_Clicker crk_gui.py
if errorlevel 1 goto :error

copy /Y "*.png" "dist\" >nul
if errorlevel 1 goto :error

echo Build complete: dist\CRK_Clicker.exe
goto :end

:error
echo Build failed.
exit /b 1

:end
pause
