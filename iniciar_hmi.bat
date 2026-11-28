@echo off
cd /d "%~dp0"
call python_autopack.bat servidor_hmi.py --puerto 8876 --abrir %*
if errorlevel 1 pause
