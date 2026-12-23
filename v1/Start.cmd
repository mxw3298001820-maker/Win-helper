@echo off
setlocal
pushd "%~dp0" || exit /b 1
py -3 -I -c "import tkinter,sys;sys.exit(sys.version_info < (3,10))" >nul 2>&1
if not errorlevel 1 (
  py -3 -E -s -B helper.py
  goto done
)
python -I -c "import tkinter,sys;sys.exit(sys.version_info < (3,10))" >nul 2>&1
if not errorlevel 1 (
  python -E -s -B helper.py
  goto done
)
echo Please install Python 3.10+ with Tcl/Tk from https://www.python.org/downloads/windows/
echo Or launch helper.py using a Python environment that has tkinter.
pause
popd
exit /b 1
:done
if errorlevel 1 pause
popd
