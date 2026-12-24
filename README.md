# Otimizador Windows 11

App pessoal para deixar o Windows 11 mais leve **com segurança**. Tudo o que ele muda pode ser
desfeito, e ele avisa antes de qualquer coisa.

---

## Como abrir

**Jeito fácil:** dê dois cliques em **`Otimizador.exe`** e clique em **Sim** no pedido de
administrador do Windows. Pode criar um atalho dele na Área de Trabalho (botão direito →
Enviar para → Área de trabalho).

- O `.exe` precisa ficar **nesta pasta**, ao lado da pasta `data` (é lá que ficam o backup e o log).
- Ele demora uns 3 segundos para abrir (se descompacta antes).
- Na primeira vez o Windows pode mostrar "O Windows protegeu o computador" (o .exe não tem
  assinatura digital): clique em **Mais informações → Executar assim mesmo**.

**Jeito alternativo:** dê dois cliques em **`iniciar.bat`** (usa o Python direto; na primeira vez
cria a pasta `.venv` e instala o que precisa).

**Refazer o .exe** depois de mudar o código: dois cliques em **`gerar_exe.bat`**.

### Modo simulação (testar sem mudar nada)

Abra um terminal na pasta do app e rode:

```
iniciar.bat --simular
```

Aparece uma faixa amarela no topo. Nesse modo o app **não muda nada** no Windows: só mostra e
anota no log o que faria.

### Interface nova (versão 2.0) e interface clássica

A partir da 2.0 o app abre com a **interface nova** (HTML/CSS/JS dentro do WebView2 do Windows, pasta
`web/`; a ponte com o Python fica em `webui/`). A lógica é a mesma de sempre (`core/`): só a tela mudou.

- Painel com o **foguete de otimização**: flutua em repouso (só animações CSS, que param quando a janela
  perde o foco), acelera com partículas durante o "Otimizar agora" e decola no fim.
- Todas as abas foram refeitas: Otimizar (linha do tempo das etapas), Ajustes (cards com risco e barra de
  pendências), Limpeza (disco em gráfico e varredura), Recomendações, Hardware, Reparos e Histórico.
- **Custo:** a interface nova usa por volta de **150 MB de RAM** (o WebView2 roda em processos próprios);
  a clássica, por volta de 40–70 MB.
- **Interface clássica:** `iniciar.bat --classico` (ou `Otimizador.exe --classico`). Ela também abre
  sozinha se o PC não tiver o WebView2 (o Windows 11 já vem com ele).
- Para depurar a tela nova: `iniciar.bat --simular --depurar` abre as ferramentas de desenvolvedor.

---

## Instalador (para passar para outras pessoas)

Dois cliques em **`gerar_instalador.bat`**: roda os testes, gera o exe e cria
`instalador\saida\Instalar Otimizador Windows 11 <versão>.exe` (precisa do Inno Setup 7). A versão fica em
`core\versao.py`; ao lançar uma versão nova, aumente ali — o instalador novo atualiza o antigo.

- Instala em `C:\Program Files\Otimizador Windows 11`, cria atalho no menu Iniciar (e, se marcado, na Área de
  Trabalho) e aparece em Configurações > Aplicativos instalados, com desinstalação.
- **Dados de cada usuário** (histórico, backups, configurações, capturas): `%LOCALAPPDATA%\Otimizador Windows 11\data`.
  A cópia avulsa (o `Otimizador.exe` fora de Arquivos de Programas) continua usando a pasta `data` ao lado do exe.
- Ao desinstalar, ele pergunta se apaga também os dados (padrão: Não, para ainda dar para desfazer otimizações).
- O instalador não é assinado digitalmente: o Windows SmartScreen pode mostrar "O Windows protegeu o computador".
  Quem for instalar clica em **Mais informações → Executar assim mesmo**. Para acabar com o aviso é preciso um
  certificado de assinatura de código (pago).

### Atualizar pelo GitHub

Botão **Procurar atualização** na barra lateral (abaixo da versão). Só consulta quando clicado: lê a release
mais nova de https://github.com/salexnht/otimizador-windows-11/releases e compara com `core\versao.py`. Se houver
versão nova, baixa o instalador da release para a pasta temporária, confere tamanho, cabeçalho e o SHA-256 que o
GitHub publica, e abre o instalador em silêncio (`/SILENT /ATUALIZAR`): ele fecha o app, atualiza por cima e abre
de novo. Cópia portátil: só abre a página da release. Modo simulação: não baixa nem instala.
Para publicar: aumente `core\versao.py`, gere o instalador e crie a release `vX.Y` com o `Instalar…exe` anexado.

## As abas

| Aba | Para que serve |
|---|---|
| **Painel** | Só o essencial: saudação, resumo do PC (espaço para liberar, memória, ajustes pendentes, inicialização), atividade recente e o botão **Otimizar agora**: um clique faz tudo o que você configurou em "⚙ Configurar o botão" — fecha os programas que você escolheu, todos de uma vez (pedido normal de fechar; os que só se escondem perto do relógio ou rodam em segundo plano são fechados à força; um que continue com janela na tela, que pode estar pedindo para salvar, só é forçado se você marcou "forçar"), limpa os caches marcados, limpa o cache de DNS e aplica os ajustes seguros que faltarem. Programas do Windows, drivers, antivírus e o próprio app nunca são fechados. Enquanto otimiza, o anel gira e mostra a porcentagem e a etapa; no fim, ✔ com o resumo ("Ver o que foi feito" mostra cada etapa). No primeiro clique abre a configuração. Sem administrador, oferece reabrir o app como administrador antes de começar. |
| **Hardware** | Uma aba com botões no topo: **Visão geral** (monitor em tempo real, avisos, sensores e sistema — o que antes ficava no Dashboard), **Processador**, **Placa de vídeo**, **Memória**, **Armazenamento** e **Rede**. |
| › **Processador** | Uso de cada núcleo, clock real, temperatura (com administrador), indício de limitação térmica e os processos que mais usam CPU agora. |
| › **Placa de vídeo** | Cada GPU: uso, VRAM, temperatura, clock, consumo, versão e data do driver e link para o site oficial do fabricante (o app não instala drivers). |
| › **Memória RAM** | Uso real x cache, memória comprometida, arquivo de paginação, módulos (velocidade configurada x do módulo — possível XMP/EXPO desligado) e quem mais usa memória. |
| › **Armazenamento** | Cada disco: tipo, barramento, saúde do Windows, contadores SMART (com administrador), TRIM, espaço livre e atividade. |
| › **Rede** | Adaptadores, velocidade do link, tráfego, gateway/DNS e um teste de latência/jitter/perda **só quando você clica** (20 pings ao roteador e 20 ao 1.1.1.1). |
| **Ajustes › Segura** | Ajustes de baixo risco: anúncios, Widgets, Copilot, transparência, mouse sem aceleração, serviços sem uso e programas que iniciam com o Windows. |
| **Ajustes › Agressiva** | Ajustes com efeitos colaterais reais (borda vermelha = risco alto). Leia o aviso de cada item antes. |
| **Limpeza** | Apaga arquivos temporários, cache de download do Windows Update (mais de 10 dias), cache de miniaturas, cache antigo de shaders e esvazia a Lixeira — só o que você marcar. **Não tem desfazer.** |
| **Programas** | Lista os programas instalados (e os apps da Store) com a recomendação para o perfil **deste PC**, vinda do Hardware Analyzer: **Recomendado desinstalar** (propaganda e testes que vêm de fábrica, "otimizadores" de fundo; num caixa também jogos e lazer), **Você decide**, **Não recomendado** (ex.: Java, banco de dados ou acesso remoto num PC comum; utilitário do fabricante num notebook) e **Não desinstalar** (recomendação forte, não trava: dá para desinstalar mesmo assim, marcando "Entendo os riscos"; drivers, bibliotecas como Visual C++/.NET, peças do Windows, o que você protegeu e, no caixa, o sistema, TEF, banco, Java, acesso remoto e periféricos). Marque vários e clique em "Desinstalar selecionados": desinstala um de cada vez (sozinho quando dá; senão abre o desinstalador do programa e espera) e confere se saiu. **Não tem desfazer:** sem ponto de restauração, porque ele não traz um programa de volta (só reinstalando). Precisa de administrador. |
| **Reparos** | Consertos comuns, um de cada vez e só ao clicar: arquivos do Windows corrompidos (DISM + SFC), rede e internet, cache de DNS, Windows Update travado, som/microfone, Explorer/menu Iniciar travados, ícones e miniaturas, Microsoft Store. Cada um diz quando usar, o que faz, quanto demora e se pede reinício. |
| **Histórico** | Lista tudo o que o app mudou, com botão para desfazer cada item ou tudo de uma vez. |

### Ponto de restauração

O Windows só cria um ponto a cada 24 h. Para cada lote de alterações ter o seu ponto, o app libera esse limite **só durante a criação** (`SystemRestorePointCreationFrequency = 0`) e devolve o valor original logo depois. Um ponto do próprio app criado há menos de 1 h é reaproveitado.

### Como aplicar uma otimização

1. Ligue o interruptor do item. Ele fica com a borda amarela ("Pendente"); **nada mudou ainda**.
2. Clique em **Aplicar alterações (N)** no topo.
3. Leia a lista do que vai mudar e confirme. Se tiver item de risco alto, marque **"Entendo os riscos"**.
4. O app cria um ponto de restauração e aplica. No fim mostra o resultado de cada item.

Clique em **"O que acontece se eu mexer nisso"** em qualquer item para ver o ganho, o efeito
colateral e como desfazer.

Itens com **"⟳ Requer reinício"** só fazem efeito depois de reiniciar o PC.

---

## Como desfazer

Do mais simples ao mais forte:

1. **Um item:** desligue o interruptor dele e clique em Aplicar. Volta ao valor que estava antes do app.
2. **Pelo Histórico:** botão **Desfazer** em cada item, ou **Desfazer tudo** no topo.
3. **Ponto de restauração:** no Histórico, clique em **Abrir Restauração do Sistema** e escolha um
   ponto chamado "Otimizador Windows 11 - antes de ...". Isso volta o Windows inteiro para aquele
   momento (seus arquivos pessoais não são afetados).
4. **Se o app nem abrir:** abra o menu Iniciar, digite **"Criar um ponto de restauração"** →
   botão **Restauração do Sistema** → escolha o ponto do Otimizador.
   Se o Windows nem iniciar: segure **Shift** e clique em **Reiniciar** → Solução de Problemas →
   Opções avançadas → **Restauração do Sistema**.

### O que NÃO volta sozinho

- **Limpeza:** o que foi apagado some de vez (são só temporários e cache, o Windows recria o que precisar). A Lixeira esvaziada também não volta.
- **Reparos:** não são alterações de configuração, então não aparecem no Histórico (ficam no log). O de rede volta um IP fixo configurado à mão para automático.
- **Apps removidos** (aba Agressiva): desfazer abre a **Microsoft Store** na página do app; você
  clica em Obter/Instalar.
- **DISM (limpeza de componentes):** depois dele não dá para desinstalar atualizações do Windows
  que já estavam instaladas.
- **Proteção do Sistema:** se o ponto de restauração falhar porque ela está desligada no C: (comum em
  notebooks), o app pergunta se liga (`Enable-ComputerRestore`) e tenta de novo. Ligada, ela não volta a
  desligar sozinha: desligue em Propriedades do Sistema → Proteção do Sistema, se quiser.

---

## Hardware Analyzer (os "olhos" do otimizador)

O `Otimizador.exe` já leva o `HardwareAnalyzer.exe` dentro dele: basta levar o `Otimizador.exe` para o outro PC.
Na primeira abertura ele é copiado para `data\Hardware Analyzer` (onde fica o perfil do PC) e o app consulta esse
perfil técnico antes de otimizar. Se houver um `HardwareAnalyzer.exe` ao lado do `Otimizador.exe` (ou a pasta
`Hardware Analyzer` ao lado desta), ele tem preferência. Os `gerar_exe.bat`/`gerar_instalador.bat` embutem o
`..\Hardware Analyzer\HardwareAnalyzer.exe`. Ele analisa o PC **uma vez**, na primeira vez que o
otimizador abre nele, em segundo plano e com prioridade baixa. Só analisa de novo se uma checagem instantânea
(sem custo) mostrar outro processador, outra placa-mãe ou outra quantidade de RAM — inclusive quando a pasta
foi copiada de outro computador. O analisador só lê o PC.

- **Tela da análise:** na primeira vez abre a janela "Análise deste PC" (o que está sendo lido, tempo, e no fim o
  resultado: tipo de aparelho, perfil, se é máquina de caixa e o que fica protegido). Dá para mandá-la para segundo
  plano; a barra lateral mostra "Analisando o PC…" / "PC analisado". Se você clicar em "Otimizar agora" no meio, a
  janela volta e a otimização só começa quando a análise termina.
- **Analisar de novo** (trocou uma peça): Hardware → Visão geral → cartão "Análise deste PC".
- **Tipo deste PC** (mesmo cartão): se a análise errou, marque desktop, notebook, mini PC, all-in-one ou
  workstation, e se é ou não caixa (PDV). Vale mais que a detecção (grava `tipo_aparelho` e `maquina_de_caixa`
  no `config\uso_trabalho.json` do analisador e analisa de novo). Ex.: leitor de código de barras plugado só para
  testar fazia o PC virar "caixa" — marque "Não é caixa".
- **Proteger um programa** (aba Programas ou cartão "Análise deste PC"): escolha o programa do caixa aberto na lista,
  ou o .exe. Protegido nunca é fechado, nunca sai da inicialização e aparece como "Não desinstalar" na aba Programas. Fica em
  `data\protegidos.json` e é copiado para o config do analisador.
- **O "Otimizar agora"** só aplica o que o analisador marca como compatível
  para este PC. Os outros ajustes aparecem nos avisos, com o motivo, e podem ser aplicados à mão pela aba Ajustes.
- **Bloqueados** (incompatível ou potencialmente prejudicial neste PC) não podem ser aplicados: o interruptor fica
  travado e o núcleo recusa. Desfazer continua sempre liberado.
- **Máquina de caixa:** programas de caixa, banco de dados local, TEF e acesso remoto do suporte nunca são fechados pelo
  "Otimizar agora" nem desativados da inicialização.
- **Grupo "Máquina de trabalho (caixa)"** na aba Segura: suspensão seletiva USB desligada, nunca suspender e não desligar
  o disco, todos só na tomada. No "Otimizar agora" eles só entram quando o analisador recomenda.
- Sem o analisador, tudo funciona como antes. O código da integração fica em `core/hardware_analyzer.py`.

## O que o app nunca mexe

- Rede, Windows Update, Defender, Xbox / Game Pass / Gaming Services e Microsoft Store — exceto pelos **Reparos**, que só rodam quando você clica (ex.: reiniciar a rede ou o Windows Update travado).
- Steam, Discord, OBS, Parsec, AnyDesk, G HUB, NVIDIA App, Cheat Engine, PCSX2 e seus bots.
- Nada de "liberador de RAM", ajuste de timer ou de rede: esses truques não ajudam e podem atrapalhar.

A lista de proteção fica em `core/protecao.py`.

---

## Arquivos importantes

| Arquivo | O que é |
|---|---|
| `data/historico.db` | Histórico V2: originais, estados, sessões e operações. **Não apague.** |
| `data/backup.json` | Cópia legível dos originais ativos (atualizada automaticamente). **Não apague.** |
| `data/backups_historico/` | Cópias de segurança do histórico (migração, rotina, recuperação). |
| `data/metricas.db` | Histórico de CPU/RAM/GPU/disco/rede por minuto (mínimo, média e pico; 7 dias, até ~7 MB). Separado do histórico de alterações; pode ser apagado sem problema. |
| `data/diagnostico.db` | Diagnósticos e suas decisões (ignorar/adiar/silenciar). Separado do histórico de alterações; danificado → preservado e recuperado. |
| `data/log.txt` | Diário de tudo: data, hora, item, valor antigo → novo, OK/ERRO. Também dá para ver no Histórico. |
| `Otimizador.exe` | O app pronto para abrir. |
| `iniciar.bat` | Abre o app pelo Python (instala o que precisa na primeira vez). |
| `gerar_exe.bat` | Roda os testes e gera o `Otimizador.exe` de novo. A pasta `build` é temporária dele. |
| `rodar_testes.bat` / `tests/` | Testes automáticos (veja abaixo). |
| `lib/LibreHardwareMonitor` | Biblioteca que lê a temperatura do processador (LibreHardwareMonitor v0.9.6). |
| `requirements.txt` | Dependências (CustomTkinter, pythonnet, psutil). |

### Temperatura do processador

O Windows não informa a temperatura do Ryzen sozinho. O app usa a biblioteca
**LibreHardwareMonitor**, que lê o sensor pelo driver **PawnIO** (já estava instalado neste PC).
Se o PawnIO for desinstalado, o card mostra "Indisponível"; para reinstalar, baixe o
`PawnIO_setup.exe` em github.com/namazso/PawnIO.Setup/releases. O app **só lê** o sensor.

Referência para o 5800X3D: até 60 °C tranquilo · 60–80 °C normal em jogo · 80–88 °C quente ·
acima de 88 °C perto do limite (90 °C), ele reduz o clock.

---

## Avisos para o seu PC

- **Windows Insider (build 26300):** o item "Telemetria no mínimo" pode fazer o Windows Update
  **parar de oferecer novas builds Insider**. Se quiser continuar recebendo builds, não aplique.
- **Integridade de memória (HVCI):** desligar reduz a segurança e alguns anti-cheats exigem ela ligada.
- **Win+G:** o item "Game Bar e gravação desligados" corta a gravação, mas o Win+G ainda abre o
  painel nas builds novas. O item separado "Atalho Win+G desativado" tenta bloquear a tecla — só
  tira o atalho, não muda desempenho, e em builds Insider pode não funcionar.

---

## Problemas comuns

| Problema | Solução |
|---|---|
| "Sem privilégios de administrador" no rodapé | Feche e abra pelo `iniciar.bat`, aceitando o pedido do Windows. |
| Ponto de restauração não foi criado | A Proteção do Sistema pode estar desligada no C:. Menu Iniciar → "Criar um ponto de restauração" → selecione C: → Configurar → Ativar. |
| Item mostra "Não disponível" | Aquilo não existe neste PC (ex.: serviço não instalado). Nada a fazer. |
| Limpeza do DISM sem análise | Ela só funciona com o app como administrador e leva de 1 a 3 minutos para analisar. |
| Temperatura "Indisponível" | Abra como administrador. Se continuar, o driver PawnIO pode ter sido removido (veja "Temperatura do processador"). |
| Algo ficou estranho depois de aplicar | Histórico → Desfazer no item. Se não resolver, use o ponto de restauração. |

---

## Testes automáticos

Dois cliques em **`rodar_testes.bat`**. Grupos: `rodar_testes.bat rapidos` (unidade + histórico + simulação, poucos segundos; é o que o `gerar_exe.bat` usa) e `rodar_testes.bat completo` (tudo, antes de uma versão final). Também dá para rodar uma categoria só.

| Categoria | O que faz | Mexe no Windows? |
|---|---|---|
| `unidade` | Lógica pura (backup, desfazer, proteções, limpeza…) com um registro **falso** em memória | Não lê nem altera |
| `leitura` | Lê o estado real de todos os itens, do diagnóstico e dos sensores | Só lê |
| `simulacao` | Aplica e desfaz **tudo** em modo simulação e confere que nada mudou | Não altera |
| `historico` | Banco SQLite: migração (com falhas provocadas em cada etapa), recuperação, sessões, conflitos, exportação | Não altera (pasta temporária) |
| `migracao` | Ensaia a migração numa **cópia** dos seus dados reais (os reais só são lidos) | Não altera |
| `interface` | Abre a janela em simulação e testa as abas e interruptores | Não altera |
| `sistema` | Só roda se pedir: `rodar_testes.bat sistema`. Grava de verdade, mas **apenas** na chave de teste `HKCU\Software\OtimizadorTeste`, apagada no fim | Só a chave de teste |

Durante os testes uma **trava de segurança** (`tests/base.py`) bloqueia qualquer escrita real
no registro, comandos que alteram o sistema, exclusão de arquivos fora da pasta temporária,
e usa uma pasta de dados temporária — o `data/` real nunca é tocado.
O `gerar_exe.bat` roda os testes antes e **não gera o .exe se algum falhar**.

---

## Histórico V2 (banco de dados)

Desde a V2 o histórico fica em **`data/historico.db`** (SQLite, com controle de versão do banco).

- **Na primeira abertura da V2** os dados antigos são migrados automaticamente: antes, `backup.json`
  e `log.txt` são **copiados** para `data/backups_historico/<data>_migracao_v1/` (cópias conferidas).
  A migração é feita num arquivo temporário e conferida item a item; só então vira o banco.
  Se algo der errado, **nada muda**: o app avisa e continua funcionando como na versão anterior.
- **`backup.json` continua existindo** como cópia legível, atualizada a cada alteração (mesmo
  formato antigo — a versão anterior do app ainda consegue usá-lo).
- **Estados**: Aplicada · Pendente de reinício · Alterada fora do app · Falhou · Desconhecido.
- **Alterada fora do app**: o app **não sobrescreve** sozinho. Você escolhe:
  *Restaurar original* (pede confirmação) ou *Manter como está* (o app para de controlar o item).
  O *Desfazer tudo* pula esses itens.
- **Sessões**: cada clique em Aplicar vira uma sessão (data, aba, ponto de restauração,
  resultados). Dá para **desfazer uma sessão inteira**.
- **Exportar JSON**: botão na aba Histórico → `data/exportacoes/historico_<data>.json`.
- **Recuperação**: ao abrir, o banco é verificado. Se estiver danificado, ele é guardado à parte
  e restaurado da cópia mais recente (as cópias de rotina ficam em `data/backups_historico/`,
  as 5 últimas); o que estiver no `backup.json` e faltar na cópia é reincorporado.
- **Voltar para a versão anterior do app**: o `gerar_exe.bat` guarda o executável anterior em
  `versoes_anteriores\Otimizador_anterior.exe`; ele lê o `backup.json`, que continua atualizado.

---

## Dashboard e monitoramento (V2)

- **Reconhece o hardware sozinho**: CPU AMD/Intel, GPUs NVIDIA/AMD/Intel (integrada ou dedicada;
  adaptadores virtuais como o Parsec são ignorados), módulos de RAM, discos (tipo, barramento,
  letras) e placas de rede.
- **Fontes de dados independentes**: uso de CPU/RAM/disco/rede (psutil), GPU NVIDIA direto pelo
  driver (NVML), GPU AMD/Intel pelos contadores do Windows, temperatura e clock real da CPU
  (LibreHardwareMonitor, precisa de administrador).
- **Leve e adaptativo**: só lê enquanto o Dashboard está aberto e a janela não está minimizada.
  Se uma fonte ficar cara, o intervalo dela aumenta sozinho; se der erro 3 vezes seguidas, ela é
  suspensa por um tempo (30 s, 60 s, ... até 10 min) sem afetar as outras. Clique em
  **"Sensores"** no Dashboard para ver o estado de cada uma.
- **Nunca mostra dado falso**: sensor sem leitura aparece como "indisponível" com o motivo.
- **Temperatura**: o limite térmico só é usado quando vem de fonte confiável (o próprio
  processador Intel informa; para AMD, a especificação oficial do modelo). Sem isso a temperatura
  é mostrada sem classificação ("limite térmico não identificado").
- **Avisos informativos** (não são diagnóstico): CPU/GPU ocupadas com o PC em repouso, pouca
  memória disponível (o cache não conta), disco muito ocupado, processador no limite térmico.
  Só aparecem com pelo menos 1 minuto de dados e somem após 30 s normais.
- **Consumo do próprio app**: o teste `consumo` mede Dashboard aberto, minimizado e outra aba e registra
  média, mediana, percentil 95 e pico de CPU, RAM, disco e a CPU do PC inteiro (`tests/ultimo_consumo.json`).
  Os critérios estão escritos no próprio teste ANTES de rodar, incluindo a comparação com uma referência
  fixa (`tests/consumo_referencia.json`) para pegar regressões; a referência só muda se for apagada.
- **Por que a memória varia (62 MB × ~95–128 MB)**: o app sem o monitor usa ~62 MB. Abrir o Dashboard (ou uma
  aba de hardware) carrega as fontes do monitor: GPU (NVML e contadores do Windows, ~28 MB), as demais (~5 MB)
  e, só como administrador, o .NET que lê a temperatura da CPU (~33 MB). Pausar o monitor (minimizar, outra aba)
  zera a CPU, mas não descarrega essas bibliotecas — o .NET nem pode ser descarregado de um processo. Sem
  administrador o .NET não é mais carregado (antes era, só para descobrir que não tinha permissão).
- **Nada é aplicado com informação incompleta**: o interruptor de cada ajuste só é liberado depois que o estado
  atual é lido; "Aplicar alterações" fica bloqueado enquanto qualquer estado está sendo relido, e "Aplicar
  ajuste…" (Recomendações) fica bloqueado enquanto o diagnóstico está verificando.
- **Abertura sem travamento**: as abas são montadas na primeira vez que você as abre (antes as 11 eram
  pré-montadas logo depois de abrir, travando a tela por até ~2,6 s). A aba aparece na hora com
  "Carregando…" e o conteúdo entra em seguida, aos poucos. Também foi neutralizado um redesenho da
  janela inteira que a barra de rolagem do CustomTkinter fazia a cada mudança de tamanho do conteúdo.

### Abas de hardware e histórico de métricas (etapa 3b)

- Cada aba (Processador, Placa de vídeo, Memória RAM, Armazenamento, Rede) usa o mesmo monitor do
  Dashboard e **só lê enquanto está visível**. Coletas mais caras (lista de processos, SMART,
  espaço, configuração de rede) rodam numa thread a cada 5–30 s e só com a aba aberta.
- **Histórico por minuto** (`data/metricas.db`): mínimo, média e **pico** de cada minuto, guardados
  por 7 dias (no máximo ~7 MB, se o monitor ficar aberto a semana inteira). Só grava enquanto alguma
  tela do monitor está aberta. No modo simulação fica só na memória. Um problema nesse arquivo nunca
  afeta o histórico de alterações (`historico.db`); se ele se danificar, é guardado ao lado e recriado.
- **Picos não somem**: uso de CPU, disco e rede vem de contadores acumulados, então nenhum instante fica
  de fora. Nos gráficos de 24 h e 7 dias cada ponto junta vários minutos, mas guarda o MAIOR pico deles.
- **Gráficos** em todas as abas de hardware (um por GPU/disco, para qualquer fabricante), com 1 h, 24 h
  e 7 dias: linha forte = média, linha clara = pico, ponto laranja = maior pico do período com valor
  e horário. Trechos em branco = app fechado. Passe o mouse para ver horário, média, pico e mínimo.
- **Sem administrador** tudo funciona; o que depende de permissão (temperatura da CPU, SMART) aparece
  como indisponível com o motivo. Se uma coleta falhar, a aba mostra um aviso e o resto continua.
- Tudo é somente leitura. O único item que envia algo pela rede é o teste de latência, e só ao clicar.

## Motor de diagnóstico e aba Recomendações (Etapas 4a e 4b)

> **O que cada `Otimizador.exe` tem (para não confundir o que existe no código com o que você vê):**
>
> | Versão do exe | Aba Recomendações | Diagnóstico rodando | `diagnostico.db` |
> |---|---|---|---|
> | Etapa 4a | **não** (o motor existia só no código e nos testes) | não | não é criado |
> | **Etapa 4b (atual)** | **sim** | sim, em segundo plano, ~8 s depois de abrir | criado na 1ª abertura |
>
> Na 4a as únicas mudanças visíveis foram a linha "Leitura de páginas do disco" (cartão de RAM) e a
> coluna "Erros não corrigidos" (aba Armazenamento). A versão anterior fica em `versoes_anteriores\`.

### Aba Recomendações (4b)

- **Tela principal:** resumo ("Nenhum problema identificado nas N verificações concluídas" ou quantas merecem
  atenção), cartões do que merece atenção, preferências, o que **ainda não foi verificado** (sempre visível, com
  o motivo) e a saúde dos discos. Detalhes técnicos, informações, verificações sem achados e itens ignorados
  ficam recolhidos.
- **Cada cartão:** o problema/observação, o nível (Observação · Hipótese · Problema confirmado), as evidências,
  o que sugerimos, o risco e se dá para desfazer. Botões: Ignorar (com motivo opcional), Adiar 7 dias,
  Silenciar avisos (só saúde de disco — o disco continua aparecendo na área de saúde) e, quando existe um
  ajuste reversível ligado à recomendação, **Aplicar ajuste…**.
- **Aplicar** usa o fluxo de sempre: confirmação, ponto de restauração, backup do valor original e sessão no
  Histórico ("Recomendação: …"). **Desfazer é pelo Histórico.** Na 1ª versão só o modo de economia de
  energia (R20 → plano Equilibrado) tem ajuste ligado; as demais recomendações orientam, sem alterar nada.
- **Leveza:** a 1ª verificação começa ~8 s depois de abrir, numa thread (a tela não para). Depois só reavalia
  quando algo muda: um ajuste aplicado/desfeito (recoleta só energia, pendências, TRIM e espaço), uma decisão
  sua (sem consultar o Windows), dados novos de memória (no máximo a cada 30 min) ou "Verificar agora".
  Discos e registros do otimizador ficam em cache e são os mesmos que a aba Armazenamento usa.
- **Acompanhamento:** cada ação guarda o motivo original (que continua registrado depois de resolvida) e dois
  resultados separados: **estado** (o diagnóstico ainda vê o problema? corrigido / persiste / desfeito) e
  **desempenho** (antes × depois na mesma métrica, com dados suficientes dos dois lados e sem outras mudanças
  no período; senão "inconclusivo"; uma diferença nunca é atribuída automaticamente ao ajuste).

### Motor de diagnóstico (4a)

- **Só observa e explica: nunca altera o Windows.** Fica em `core/inteligencia/`; as regras e os limites
  estão em `docs/etapa4_regras.md` (Partes G e H) e exemplos em `docs/etapa4a_exemplos.md`.
- **9 regras na 1ª versão:** velocidade da RAM (hipótese), memória comprometida e falta de RAM física,
  GPU sem driver, idade do driver (só informação), espaço no C:, saúde dos discos, TRIM, reinício pendente e
  modo de energia (preferência).
- **Três níveis, nunca misturados:** observação (fato), hipótese (com a outra explicação escrita) e problema
  confirmado. Cada evidência diz a origem: documentado, heurística nossa, alerta do dispositivo, contadores ou medido.
- **"Nada encontrado" e "não há evidência suficiente" são resultados válidos**; o que não pôde ser avaliado
  aparece com o motivo (ex.: contadores de disco exigem administrador).
- **Suas decisões** (ignorar, adiar, silenciar a saúde do disco, reativar) ficam em `data/diagnostico.db`,
  separado do histórico de alterações. Uma recomendação ignorada só volta se a situação mudar de forma relevante,
  uma vez, dizendo o que mudou.
- **Integridade do diagnostico.db:** migrações numa transação (cópia antes), verificação ao abrir, cópia de
  rotina diária (5 últimas, em `data/backups_diagnostico`). Se estiver danificado: o arquivo é preservado, a
  cópia mais recente é usada, o que der para ler é somado e `relatorio_recuperacao_diagnostico.json` diz o que
  foi recuperado e o que pode ter sido perdido. Se nada der certo, o motor segue sem memória e o resto do app
  não é afetado.
- **Custo medido neste PC:** coleta ~3–5 s esperando o Windows (30–60 ms de CPU do app), avaliação 20–55 ms,
  ~2–4 MB de RAM; durante a verificação a tela não teve nenhuma pausa acima de 150 ms.
- **Novo dado:** "Leitura de páginas do disco" (contador oficial do Windows, ~0,03 ms por leitura) aparece no
  cartão de RAM e é gravado no histórico; nunca é usado sozinho para concluir falta de RAM.

## Recuperação do histórico (conservadora)

Se o `historico.db` estiver danificado ao abrir: uma **cópia conferida** do arquivo danificado é
guardada antes de tudo; o que ainda for legível é resgatado; isso é juntado com a cópia de
segurança mais recente e com o `backup.json`. Quando as fontes **discordam** sobre um item, o app
**não escolhe sozinho**: o item fica em "Conflito de recuperação" (aplicar/desfazer bloqueados) e
você escolhe a versão na aba Histórico. Um relatório (`relatorio_recuperacao.json`) diz o que veio
de onde e o que pode ter se perdido.


Os textos técnicos (estado lido no registro, comandos, caminhos, números secundários das medições) ficam atrás de **"Ver detalhes"** em cada cartão.
