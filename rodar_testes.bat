@echo off
title Testes do Otimizador
cd /d "%~dp0"

rem Uso: rodar_testes.bat               = unidade + leitura + simulacao + interface
rem      rodar_testes.bat unidade       = so uma categoria
rem      rodar_testes.bat sistema       = escrita real SO na chave de teste HKCU\Software\OtimizadorTeste
rem Nenhum teste altera configuracoes reais do Windows (ver tests\base.py).

if not exist ".venv\Scripts\python.exe" (
    echo ERRO: rode o iniciar.bat primeiro.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" -m tests.run %*
pause
