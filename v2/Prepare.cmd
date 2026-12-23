@echo off
setlocal
echo This step downloads the Python container and a 1.9 GB local coding model.
echo It will not install applications or modify your project.
echo Open Docker Desktop and Ollama first. Press Ctrl+C to cancel.
pause
where docker.exe >nul 2>&1 || goto missing
where ollama.exe >nul 2>&1 || goto missing
docker.exe --host=npipe:////./pipe/docker_engine pull python:3.12-slim || goto fail
ollama.exe pull qwen2.5-coder:3b || goto fail
echo Ready. Open Auto.cmd and try the example.
pause
exit /b 0
:missing
echo Install Docker Desktop and Ollama, then reopen this file.
:fail
echo Setup incomplete. Read the message above and try again.
pause
exit /b 1
