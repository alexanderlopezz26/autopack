@echo off
setlocal
cd /d "%~dp0"
set "AUTOPACK_PY=%~dp0.venv-core\Scripts\python.exe"
if not exist "%AUTOPACK_PY%" (
  echo AutoPack no encontro .venv-core. Usa AutoPack-portable-x64.zip (AutoPack.exe) o crea .venv-core para desarrollo. 1>&2
  pause
  exit /b 1
)
"%AUTOPACK_PY%" -c "import sys; sys.exit(0 if sys.version_info[:3] == (3,14,11) else 1)" >nul 2>&1
if errorlevel 1 (
  echo La instalacion de AutoPack no usa CPython 3.14.11. Repara la instalacion antes de iniciar. 1>&2
  pause
  exit /b 1
)
"%AUTOPACK_PY%" servidor_hmi.py --puerto 0 --abrir --vista operaciones %*
if errorlevel 1 pause
exit /b %ERRORLEVEL%
