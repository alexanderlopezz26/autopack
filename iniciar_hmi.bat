@echo off
setlocal
cd /d "%~dp0"
if exist ".venv-core\Scripts\python.exe" (
  ".venv-core\Scripts\python.exe" servidor_hmi.py --puerto 0 --abrir --vista operaciones %*
) else (
  call python_autopack.bat servidor_hmi.py --puerto 0 --abrir --vista operaciones %*
)
if errorlevel 1 pause
