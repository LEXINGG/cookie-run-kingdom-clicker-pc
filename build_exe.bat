@echo off
setlocal
cd /d "%~dp0"

if not exist "ok!.png" goto :missing_template
if not exist "CRK_Clicker.spec" goto :missing_spec

python -m pip install -r requirements.txt
if errorlevel 1 goto :error

python -m PyInstaller --noconfirm CRK_Clicker.spec
if errorlevel 1 goto :error

copy /Y "*.png" "dist\" >nul
if errorlevel 1 goto :error

if not exist "dist\CRK_Clicker.exe" goto :error
for %%F in (*.png) do if not exist "dist\%%F" goto :missing_dist_asset

echo Build complete: "%~dp0dist\CRK_Clicker.exe"
goto :end

:missing_template
echo Build failed: required template "ok!.png" is missing.
exit /b 1

:missing_spec
echo Build failed: CRK_Clicker.spec is missing.
exit /b 1

:missing_dist_asset
echo Build failed: a PNG template was not copied to dist.
exit /b 1

:error
echo Build failed.
exit /b 1

:end
pause
