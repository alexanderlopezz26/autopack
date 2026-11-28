@echo off
setlocal
cd /d "%~dp0"
".venv\Scripts\python.exe" -c "import sys" >nul 2>&1
if errorlevel 1 (
  if exist "%LocalAppData%\Programs\Python\Python311\python.exe" (
    "%LocalAppData%\Programs\Python\Python311\python.exe" -m venv .venv
  ) else (
    py -3.11 -m venv .venv
  )
)
".venv\Scripts\python.exe" -c "import sys" >nul 2>&1
if errorlevel 1 (
  echo No se pudo crear el entorno. Instala Python 3.11.
  pause
  exit /b 1
)
.venv\Scripts\python.exe -m pip install -r requirements-ia.txt
set "AUTOPACK_RESULTADO=%ERRORLEVEL%"
pause
exit /b %AUTOPACK_RESULTADO%
