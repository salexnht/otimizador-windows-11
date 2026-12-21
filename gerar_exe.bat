@echo off
title Gerar Otimizador.exe
cd /d "%~dp0"

rem Gera o Otimizador.exe nesta pasta (ao lado da pasta data).
rem Precisa ter rodado o iniciar.bat ao menos uma vez (cria a .venv).

if not exist ".venv\Scripts\python.exe" (
    echo ERRO: rode o iniciar.bat primeiro.
    pause
    exit /b 1
)

echo [1/3] Instalando ferramentas ...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r requirements.txt pyinstaller
if errorlevel 1 goto erro

echo [2/3] Rodando os testes rapidos (nada e alterado no Windows) ...
".venv\Scripts\python.exe" -m tests.run rapidos
if errorlevel 1 (
    echo ERRO: os testes falharam. O executavel NAO foi gerado.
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

echo [3/3] Gerando o executavel (leva 1 a 3 minutos) ...
if exist "Otimizador.exe" (
    if not exist "versoes_anteriores" mkdir "versoes_anteriores"
    copy /y "Otimizador.exe" "versoes_anteriores\Otimizador_anterior.exe" >nul
)
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --onefile --windowed ^
    --uac-admin --name Otimizador --icon "%~dp0assets\icone.ico" ^
    --distpath . --workpath build --specpath build ^
    --add-data "%~dp0lib\LibreHardwareMonitor;lib\LibreHardwareMonitor" ^
    --add-data "%~dp0web;web" --collect-all webview %HA_ARG% ^
    --collect-data customtkinter --collect-all clr_loader --collect-all pythonnet ^
    --hidden-import clr ^
    main.py
if errorlevel 1 goto erro

echo.
echo Pronto: Otimizador.exe criado nesta pasta.
pause
exit /b 0

:erro
echo ERRO ao gerar o executavel.
pause
exit /b 1