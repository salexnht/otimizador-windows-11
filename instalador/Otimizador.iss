; Instalador do Otimizador Windows 11 (Inno Setup 7). Gere com o gerar_instalador.bat.
; Instala em Arquivos de Programas; os dados de cada usuário ficam em %LOCALAPPDATA%\Otimizador Windows 11.

#define Nome "Otimizador Windows 11"
#ifndef Versao
  #define Versao "1.0"
#endif

[Setup]
; Não mude o AppId: é ele que faz uma versão nova atualizar a antiga em vez de instalar duas.
AppId={{30F43D6C-3E24-4181-942B-91B201925371}
AppName={#Nome}
AppVersion={#Versao}
AppVerName={#Nome} {#Versao}
DefaultDirName={autopf}\{#Nome}
DefaultGroupName={#Nome}
DisableProgramGroupPage=yes
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
; Windows 11
MinVersion=10.0.22000
OutputDir=saida
OutputBaseFilename=Instalar Otimizador Windows 11 {#Versao}
SetupIconFile=..\assets\icone.ico
UninstallDisplayIcon={app}\Otimizador.exe
UninstallDisplayName={#Nome}
InfoBeforeFile=antes_de_instalar.txt
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
; Fecha o Otimizador aberto antes de atualizar
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "pt"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "atalho_area"; Description: "Criar atalho na Área de Trabalho"; GroupDescription: "Atalhos:"

[Files]
Source: "app\Otimizador.exe"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#Nome}"; Filename: "{app}\Otimizador.exe"
Name: "{autodesktop}\{#Nome}"; Filename: "{app}\Otimizador.exe"; Tasks: atalho_area

[Run]
Filename: "{app}\Otimizador.exe"; Description: "Abrir o Otimizador agora"; Flags: nowait postinstall skipifsilent shellexec
; Botão "Atualizar" do app: o instalador roda em silêncio com /ATUALIZAR e abre o Otimizador de novo no fim.
Filename: "{app}\Otimizador.exe"; Flags: nowait shellexec; Check: AtualizacaoPeloApp

[Code]
function AtualizacaoPeloApp: Boolean;
begin
  Result := WizardSilent and (Pos('/ATUALIZAR', UpperCase(GetCmdTail)) > 0);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Pasta: String;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    Pasta := ExpandConstant('{localappdata}\{#Nome}');
    if DirExists(Pasta) and not UninstallSilent then
      if MsgBox('Apagar também os dados do Otimizador deste usuário (histórico de alterações, backups, ' +
                'configurações e capturas de FPS)?' + #13#10#13#10 +
                'As otimizações aplicadas continuam no Windows. Se ainda quiser desfazer alguma, escolha "Não", ' +
                'reinstale e use o Histórico; depois desinstale de novo.',
                mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
        DelTree(Pasta, True, True, True);
  end;
end;
