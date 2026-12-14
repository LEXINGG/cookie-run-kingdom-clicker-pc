@echo off
setlocal enabledelayedexpansion

pip install pyinstaller opencv-python numpy mss pyautogui pywin32

rem Все png вшиваются внутрь exe, рядом ничего класть не нужно
set ADD=
for %%f in (*.png) do if /I not "%%f"=="debug_frame.png" set ADD=!ADD! --add-data "%%f;."

pyinstaller --onefile --windowed --name CRK_Clicker !ADD! crk_gui.py

echo.
echo Gotovo: dist\CRK_Clicker.exe (картинки уже внутри)
pause
