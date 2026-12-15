@echo off
setlocal
cd /d "%~dp0"
echo === Gesture Control setup ===
where py >nul 2>nul
if %errorlevel%==0 (
  set PY=py -3.12
  py -3.12 --version >nul 2>nul || set PY=py -3.11
  %PY% --version >nul 2>nul || set PY=py -3.10
) else (
  set PY=python
)
echo Using: %PY%
%PY% --version
if not exist .venv (
  %PY% -m venv .venv || goto :fail
)
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
python -m pip install -r requirements.txt || goto :fail
echo.
echo Setup complete. Start the app with run.bat
pause
exit /b 0
:fail
echo.
echo Setup failed. Install Python 3.10, 3.11 or 3.12 (64-bit) from python.org and tick "Add to PATH", then retry.
pause
exit /b 1
