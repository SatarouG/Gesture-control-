@echo off
rem Optional: builds a standalone GestureControl.exe (no Python needed to run it).
cd /d "%~dp0"
call .venv\Scripts\activate.bat || (echo Run setup.bat first. & pause & exit /b 1)
python -m pip install pyinstaller
pyinstaller --noconfirm --clean --windowed --name GestureControl ^
  --collect-all mediapipe --collect-all customtkinter --hidden-import winsound main.py
echo.
echo Done. Find it in dist\GestureControl\GestureControl.exe
pause
