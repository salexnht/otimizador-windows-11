@echo off
title Gerar instalador do Otimizador
cd /d "%~dp0"

rem Gera instalador\saida\Instalar Otimizador Windows 11 <versao>.exe (para passar para outras pessoas).
rem Precisa da .venv (rode o iniciar.bat uma vez) e do Inno Setup 7 (https://jrsoftware.org/isinfo.php).

if not exist ".venv\Scripts\python.exe" (
    echo ERRO: rode o iniciar.bat primeiro.
    pause
    exit /b 1
)

set "ISCC="
for %%P in ("%LOCALAPPDATA%\Programs\Inno Setup 7\ISCC.exe" "%ProgramFiles%\Inno Setup 7\ISCC.exe" "%ProgramFiles(x86)%\Inno Setup 7\ISCC.exe" "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe") do (
    if exist %%P if not defined ISCC set "ISCC=%%~P"
)
if not defined ISCC (
    echo ERRO: Inno Setup nao encontrado. Instale em https://jrsoftware.org/isinfo.php
    pause
    exit /b 1
)

if not exist build mkdir build
".venv\Scripts\python.exe" -c "from core.versao import VERSAO; print(VERSAO)" > build\versao.txt
set /p VERSAO=<build\versao.txt

echo [1/4] Instalando ferramentas ...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r requirements.txt pyinstaller
if errorlevel 1 goto erro

echo [2/4] Rodando os testes rapidos (nada e alterado no Windows) ...
".venv\Scripts\python.exe" -m tests.run rapidos
if errorlevel 1 (
    echo ERRO: os testes falharam. O instalador NAO foi gerado.
    pause
    exit /b 1
)

rem O Hardware Analyzer vai DENTRO do Otimizador.exe (analisa o PC na primeira vez que o app abre).
set "HA_ARG="
if exist "%~dp0..\Hardware Analyzer\HardwareAnalyzer.exe" (
    set HA_ARG=--add-data "%~dp0..\Hardware Analyzer\HardwareAnalyzer.exe;hardware_analyzer"
) else (
    echo AVISO: ..\Hardware Analyzer\HardwareAnalyzer.exe nao encontrado; o exe sai sem o analisador.
)

echo [3/4] Gerando o executavel (1 a 3 minutos) ...
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --onefile --windowed ^
    --uac-admin --name Otimizador --icon "%~dp0assets\icone.ico" ^
    --distpath instalador\app --workpath build --specpath build ^
    --add-data "%~dp0lib\LibreHardwareMonitor;lib\LibreHardwareMonitor" ^
    --add-data "%~dp0web;web" --collect-all webview %HA_ARG% ^
    --collect-data customtkinter --collect-all clr_loader --collect-all pythonnet ^
    --hidden-import clr ^
    main.py
if errorlevel 1 goto erro

echo [4/4] Gerando o instalador (versao %VERSAO%) ...
"%ISCC%" /Q /DVersao=%VERSAO% instalador\Otimizador.iss
if errorlevel 1 goto erro

echo.
echo Pronto: instalador\saida\Instalar Otimizador Windows 11 %VERSAO%.exe
pause
exit /b 0

:erro
echo ERRO ao gerar o instalador.
pause
exit /b 1
