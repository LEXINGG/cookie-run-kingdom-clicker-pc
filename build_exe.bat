@echo off
pip install -r requirements.txt
python build.py
if errorlevel 1 (
    echo.
    echo BUILD FAILED - see the error above
) else (
    echo.
    echo DONE: dist\CRK_Clicker.exe
)
pause
