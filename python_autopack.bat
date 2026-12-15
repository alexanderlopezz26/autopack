@echo off
setlocal DisableDelayedExpansion
set "AUTOPACK_PY=%~dp0.venv-core\Scripts\python.exe"
if not exist "%AUTOPACK_PY%" (
  echo No se encontro .venv-core. Usa AutoPack-portable-x64.zip (AutoPack.exe) o crea el entorno para desarrollo. 1>&2
  exit /b 1
)
"%AUTOPACK_PY%" -c "import sys; sys.exit(0 if sys.version_info[:3] == (3,14,11) else 1)" >nul 2>&1
if errorlevel 1 (
  echo AutoPack requiere CPython 3.14.11 en .venv-core. 1>&2
  exit /b 1
)
"%AUTOPACK_PY%" %*
exit /b %ERRORLEVEL%
