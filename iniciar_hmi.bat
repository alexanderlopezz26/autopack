@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -c "import tensorflow, psycopg" >nul 2>&1
  if not errorlevel 1 (
    ".venv\Scripts\python.exe" servidor_hmi.py --puerto 0 --abrir --vista operaciones %*
    if errorlevel 1 pause
    exit /b
  )
)
if exist ".venv-core\Scripts\python.exe" (
  ".venv-core\Scripts\python.exe" servidor_hmi.py --puerto 0 --abrir --vista operaciones %*
) else (
  call python_autopack.bat servidor_hmi.py --puerto 0 --abrir --vista operaciones %*
)
if errorlevel 1 pause
