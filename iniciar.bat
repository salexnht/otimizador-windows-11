@echo off
chcp 65001 >nul
title Otimizador Windows 11
cd /d "%~dp0"

rem Uso: iniciar.bat              = modo real
rem      iniciar.bat --simular    = modo simulacao

if not exist ".venv\Scripts\python.exe" (
    echo [1/2] Criando ambiente virtual .venv ...
    python -m venv .venv
    if errorlevel 1 (
        echo ERRO: nao foi possivel criar o ambiente virtual. O Python esta instalado e no PATH?
        pause
        exit /b 1
    )
)

echo [2/2] Verificando dependencias ...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r requirements.txt
if errorlevel 1 (
    echo ERRO: falha ao instalar as dependencias.
    pause
    exit /b 1
)

echo Abrindo o Otimizador ...
start "" ".venv\Scripts\pythonw.exe" main.py %*
exit /b 0
