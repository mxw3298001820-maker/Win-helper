@echo off
setlocal
pushd "%~dp0" || exit /b 1
if not exist ".bridge\Scripts\python.exe" (
  echo Run Start.cmd first to install dependencies.
  goto finish
)
".bridge\Scripts\python.exe" -E -s -B selfcheck.py
if errorlevel 1 echo Check failed. See the error above.
:finish
pause
popd
endlocal
