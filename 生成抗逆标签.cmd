@echo off
setlocal
if defined RICE_PYTHON (
  "%RICE_PYTHON%" -B -c "import tkinter, openpyxl" >nul 2>&1
  if errorlevel 1 goto missing
  start "" "%RICE_PYTHON%" -B "%~dp0scripts\label-maker-gui.py"
  exit /b 0
)
python.exe -B -c "import tkinter, openpyxl" >nul 2>&1
if not errorlevel 1 (
  start "" python.exe -B "%~dp0scripts\label-maker-gui.py"
  exit /b 0
)
py.exe -3 -B -c "import tkinter, openpyxl" >nul 2>&1
if not errorlevel 1 (
  start "" py.exe -3 -B "%~dp0scripts\label-maker-gui.py"
  exit /b 0
)
:missing
echo Python with tkinter and openpyxl is required. See README.md.
pause
exit /b 1
