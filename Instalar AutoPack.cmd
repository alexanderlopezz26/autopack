@echo off
setlocal
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0instalar_autopack.ps1" %*
if errorlevel 1 (
  echo.
  echo La instalacion no termino correctamente.
  pause
  exit /b 1
)
echo.
echo Instalacion completada. Puedes iniciar AutoPack con iniciar_hmi.bat.
pause
