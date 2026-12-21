@echo off
rem Dois cliques aqui instalam o widget do Carteirada (bandeja, área de trabalho e avisos).
chcp 65001 >nul
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0instalar.ps1" %*
echo.
pause
