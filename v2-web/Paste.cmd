@echo off
setlocal
pushd "%~dp0" || exit /b 1
if not exist "bridge.py" (
  echo Extract BOTH patch files beside the original Connect.cmd and bridge.py first.
  goto finish
)
py -3.12 -I -c "import tkinter" >nul 2>&1
if not errorlevel 1 (
  py -3.12 -I -B paste_connect.py
  goto finish
)
py -3 -I -c "import tkinter,sys;sys.exit(sys.version_info < (3,10))" >nul 2>&1
if not errorlevel 1 (
  py -3 -I -B paste_connect.py
  goto finish
)
python -I -c "import tkinter,sys;sys.exit(sys.version_info < (3,10))" >nul 2>&1
if not errorlevel 1 (
  python -I -B paste_connect.py
  goto finish
)
echo Python 3.12 with Tcl/Tk required. Visit https://www.python.org/downloads/windows/
:finish
echo.
pause
popd
endlocal
