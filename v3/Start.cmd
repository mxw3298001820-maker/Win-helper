@echo off
setlocal
pushd "%~dp0" || exit /b 1
if not exist "bridge.py" (
  echo Extract all of WinHelper3.zip to a new folder first.
  goto finish
)
py -3.12 -I -c "import tkinter" >nul 2>&1
if not errorlevel 1 (
  py -3.12 -I -B start.py
  goto finish
)
py -3 -I -c "import tkinter,sys;sys.exit(sys.version_info < (3,10))" >nul 2>&1
if not errorlevel 1 (
  py -3 -I -B start.py
  goto finish
)
python -I -c "import tkinter,sys;sys.exit(sys.version_info < (3,10))" >nul 2>&1
if not errorlevel 1 (
  python -I -B start.py
  goto finish
)
echo Python 3.10+ with Tcl/Tk required. Visit https://www.python.org/downloads/windows/
:finish
echo.
pause
popd
endlocal
