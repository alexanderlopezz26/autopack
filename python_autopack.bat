@echo off
setlocal DisableDelayedExpansion
set "PYTHON_MANAGER_AUTOMATIC_INSTALL=false"
set "AUTOPACK_PY=%~dp0.venv\Scripts\python.exe"
set "AUTOPACK_PY_ARGS="
if exist "%AUTOPACK_PY%" (
  call :probar_python && goto ejecutar
)
for /f "delims=" %%P in ('where.exe $PATH:python.exe $PATH:python3.exe $PATH:py.exe 2^>nul') do (
  set "AUTOPACK_PY=%%P"
  set "AUTOPACK_PY_ARGS="
  if /i "%%~nxP"=="py.exe" set "AUTOPACK_PY_ARGS=-3"
  call :probar_python && goto ejecutar
)
echo No se encontro un Python 3 funcional. Instala Python 3 y agregalo a PATH. 1>&2
exit /b 1

:ejecutar
"%AUTOPACK_PY%" %AUTOPACK_PY_ARGS% %*
exit /b %ERRORLEVEL%

:probar_python
"%AUTOPACK_PY%" %AUTOPACK_PY_ARGS% -c "import sys; sys.exit(sys.version_info.major != 3)" >nul 2>&1
exit /b %ERRORLEVEL%
