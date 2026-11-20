@echo off
setlocal
set "PYTHONPATH=%~dp0;%~dp0..\..\src"
"%~dp0..\..\.venv\Scripts\python.exe" -m incremind_sync %*
exit /b %errorlevel%
