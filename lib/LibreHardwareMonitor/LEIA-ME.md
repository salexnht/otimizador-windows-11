# Bibliotecas do LibreHardwareMonitor (não vêm no repositório)

O Otimizador lê sensores (temperatura, clocks, ventoinhas) com o **LibreHardwareMonitor 0.9.6**
(licença MPL-2.0) e as bibliotecas que vêm junto dele (HidSharp, TaskScheduler, BlackSharp.Core,
DiskInfoToolkit, RAMSPDToolkit-NDD e as System.*.dll do .NET). Cada uma tem a própria licença, por isso
os `.dll` não são distribuídos aqui.

Para gerar o `Otimizador.exe`:

1. Baixe o LibreHardwareMonitor 0.9.6 em https://github.com/LibreHardwareMonitor/LibreHardwareMonitor/releases
2. Copie para esta pasta (`lib/LibreHardwareMonitor/`) o `LibreHardwareMonitorLib.dll` e todos os outros `.dll` que vêm no pacote.
3. Rode o `gerar_exe.bat`.

Sem essas bibliotecas o app funciona, mas sem as leituras de sensores.
