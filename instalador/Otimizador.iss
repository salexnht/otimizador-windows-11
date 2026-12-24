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
; Quem fecha o Otimizador aberto é o PrepareToInstall (abaixo). O fechamento automático do Windows (Restart
; Manager) deixa o exe do PyInstaller pendurado quando chega durante o fechamento, e a atualização trava.
CloseApplications=no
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

function SetEnvironmentVariable(Nome, Valor: String): Boolean;
  external 'SetEnvironmentVariableW@kernel32.dll stdcall';

function InitializeSetup: Boolean;
begin
  { Aberto pelo próprio app, o instalador herda as variáveis do PyInstaller, e o Otimizador novo tentaria usar a
    pasta temporária (já apagada) do antigo. Isto manda o exe novo começar do zero. }
  SetEnvironmentVariable('PYINSTALLER_RESET_ENVIRONMENT', '1');
  Result := True;
end;

{ Conta (e, se pedido, encerra) os processos do Otimizador DESTA pasta; uma cópia portátil não é afetada. }
function OtimizadorAberto(Encerrar: Boolean): Integer;
var
  Wmi, Lista, P: Variant;
  I: Integer;
begin
  Result := 0;
  try
    Wmi := CreateOleObject('WbemScripting.SWbemLocator');
    Wmi := Wmi.ConnectServer('.', 'root\CIMV2');
    Lista := Wmi.ExecQuery('SELECT * FROM Win32_Process WHERE Name = "Otimizador.exe"');
    for I := 0 to Lista.Count - 1 do
    begin
      P := Lista.ItemIndex(I);
      if not VarIsNull(P.ExecutablePath) then
        if CompareText(P.ExecutablePath, ExpandConstant('{app}\Otimizador.exe')) = 0 then
        begin
          Result := Result + 1;
          if Encerrar then
            P.Terminate(0);
        end;
    end;
  except
    Log('Não foi possível consultar os processos: ' + GetExceptionMessage);
  end;
end;

function EsperarFechar(Segundos: Integer): Boolean;
var
  I: Integer;
begin
  Result := OtimizadorAberto(False) = 0;
  for I := 1 to Segundos * 2 do
  begin
    if Result then
      Exit;
    Sleep(500);
    Result := OtimizadorAberto(False) = 0;
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if OtimizadorAberto(False) = 0 then
    Exit;
  if not WizardSilent then
    if MsgBox('O Otimizador está aberto e precisa fechar para ser atualizado.' + #13#10#13#10 +
              'Se ele estiver aplicando alguma otimização, espere terminar. Clique em OK para fechar e continuar.',
              mbConfirmation, MB_OKCANCEL) = IDCANCEL then
    begin
      Result := 'Feche o Otimizador e tente de novo.';
      Exit;
    end;
  { Pelo botão do app, ele está fechando sozinho: dá tempo antes de encerrar o que sobrar. }
  if WizardSilent and EsperarFechar(12) then
    Exit;
  Log('Otimizador ainda aberto: encerrando');
  OtimizadorAberto(True);
  if not EsperarFechar(8) then
    Result := 'Não foi possível fechar o Otimizador. Feche-o pelo Gerenciador de Tarefas e tente de novo.';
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
