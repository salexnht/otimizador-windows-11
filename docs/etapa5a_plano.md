# Etapa 5a — Captura de FPS com o PresentMon (plano detalhado para aprovação)

> Status: **implementada em 13–14/12/2026** (sem tela; a aba Jogos é a 5b). Decisões suas já incorporadas:
> download opcional com confirmação · só release oficial validada · atualização manual · captura de 60 s ·
> últimos 20 arquivos brutos com limite de espaço configurável (500 MB) e capturas preservadas · `jogos.db`
> separado · captura automática desligada · a aba Jogos abre sem o PresentMon · executável manual fora da
> lista aceito **com aviso** se assinado pela Intel. Veja a seção 7 (o que mudou em relação a este plano).

## 1. Verificações feitas antes de planejar o instalador (fonte oficial, sem baixar nada)

| Item | Resultado | Como foi verificado |
|---|---|---|
| Release oficial mais recente | **v2.6.0**, publicada em 21/09/2026, não é pré-lançamento, publicada pela conta da Intel no repositório `GameTechDev/PresentMon` | API pública do GitHub |
| Arquivo que vamos usar | **`PresentMon-2.6.0-x64.exe`** (aplicativo de console): **980.320 bytes (0,9 MB)**, um único arquivo | API (lista de arquivos da release) |
| Arquivo que NÃO vamos usar | `PresentMon-2.6.0.msi` (162 MB): aplicativo gráfico **com serviço do Windows**, desnecessário para nós | idem |
| SHA-256 publicado pelo GitHub | `b2a706bc6ad475749e3b7e3409263aa1e6906d45bdcf993f6dbc0f660188f1af` | campo `digest` da release |
| Licença | **MIT**, Copyright Intel Corporation; permite usar e redistribuir mantendo o aviso | arquivo `LICENSE.txt` do repositório |
| Redistribuição | Não vamos redistribuir (o app baixa da origem oficial). Mesmo assim guardamos o aviso de licença junto do arquivo e o mostramos na aba | — |
| Permissão | "Performance Log Users" **ou administrador**; sem administrador as informações de processo ficam incompletas | README principal do projeto |
| Assinatura digital (Authenticode) | **Valid**, assinante `CN=Intel Corporation, O=Intel Corporation, S=California, C=US`, emissor Sectigo Public Code Signing CA R36. Tamanho e SHA-256 conferidos | download de validação autorizado em 13/12/2026 (arquivo apagado depois, nunca executado) |

O que **não** faremos: adicionar o usuário ao grupo "Performance Log Users" (é configuração de segurança do
Windows). Sem administrador, a captura fica indisponível com a explicação.

## 2. Arquitetura (novo pacote `core/jogos/`, sem tela nesta parte)

```
core/jogos/
  presentmon.py   localizar · validar · instalar (download) · remover · versões validadas
  captura.py      orquestra UMA captura: processo-alvo, execução, vigia, monitor, resultado
  csv_pm.py       leitura do CSV (colunas v2, "NA", várias swapchains, arquivo truncado)
  estatisticas.py FPS, 1%/0,1% low, tempos de quadro, travadas, exibidos × apresentados
  registro.py     jogos.db (mesma integridade do diagnostico.db) + arquivos brutos (retenção)
```

**Pasta gerenciada:** `data\ferramentas\presentmon\` com o executável, o aviso de licença e um `manifesto.json`
(versão, SHA-256, URL de origem, data, "gerenciado pelo otimizador"). **Remover** apaga só os arquivos listados
no manifesto. Um executável escolhido manualmente fica onde está (só o caminho e o SHA são guardados) e **nunca**
é apagado pelo app. Nada no PATH, nenhum serviço, nada fora dessa pasta.

**Versões validadas:** tabela fixa no código (`VERSOES_VALIDADAS`) com versão, URL, tamanho exato e SHA-256.
Versão nova = mudança de código depois de validada (atualização manual, nunca automática).

**Instalação (só depois do seu "Instalar"):**
1. Mostra versão, tamanho (0,9 MB), origem e finalidade; espera a confirmação.
2. Baixa por HTTPS para um arquivo `.parcial`, calculando o SHA-256 enquanto baixa; aborta se passar do tamanho
   esperado ou estourar o tempo.
3. Confere **SHA-256 fixo** e **assinatura digital válida da Intel**. Qualquer divergência → apaga o parcial,
   **nada é executado**, e a aba explica o motivo.
4. Só então renomeia para o nome final e grava o manifesto.

**Antes de CADA captura** o SHA é conferido de novo (1 MB, instantâneo): um arquivo trocado depois da instalação
não roda.

**Seleção manual (sem internet):** aceita se o SHA estiver na lista validada. *Decisão sua:* aceitar também um
executável **assinado pela Intel, versão 2.x**, que não está na lista, com o aviso "versão não validada por nós"?
(Recomendo aceitar com aviso, desde que as colunas do CSV sejam conferidas na primeira captura.)

**Execução de uma captura (sob demanda):**
```
PresentMon-2.6.0-x64.exe --process_id <PID> --output_file <arquivo>.csv --timed 60 --terminate_after_timed
  --terminate_on_proc_exit --session_name OtimizadorW11 --no_console_stats --v2_metrics
```
- Sem janela, sem `--restart_as_admin`; sessão ETW com nome próprio (não interfere em CapFrameX, FrameView etc.).
- O processo fica num **Job Object do Windows com "matar ao fechar"**: se o otimizador fechar ou travar, o
  PresentMon morre junto.
- **Vigia:** se passar de duração + 15 s, encerra; se não sair, mata.
- Uma captura por vez. Captura automática: desligada.
- Durante a captura o **monitor** do app grava CPU, GPU, disco e memória a cada segundo, **mesmo com a janela
  minimizada** (você estará no jogo). Isso vale só durante a captura.

**Escolha do jogo:** lista dos processos que estão usando a GPU (leitura nova: uso de GPU por processo, pelos
mesmos contadores do Gerenciador de Tarefas), com os demais disponíveis em "mostrar todos".

**Resultados calculados por nós** (definições fixas e testadas):
- FPS médio (quadros ÷ tempo), **1% low / 0,1% low** = FPS equivalente aos percentis 99 / 99,9 do tempo de
  quadro;
- tempo de quadro p50 / p95 / p99; quadros **apresentados × exibidos**;
- **travada** = quadro > 2× a mediana móvel **e** > mediana + 8 ms (🧪 heurística ajustável); quantas, quando e de
  quanto;
- limitante provável (`MsCPUBusy` × `MsGPUBusy` × tempo de quadro): **no máximo hipótese**, com as alternativas
  escritas (limite de FPS, V-Sync, menu/carregamento);
- em cada travada, o que o monitor registrava naquele segundo: **observação**, nunca causa;
- várias swapchains: usa a que tem mais quadros e informa as outras.

**`jogos.db`:** uma linha por captura (jogo, executável, duração, versão e SHA do PresentMon, driver da GPU,
números, situação: completa / parcial / falhou / inconclusiva, arquivo bruto, preservada). Mesma proteção do
`diagnostico.db` (migrações com cópia, verificação, recuperação conservadora). Para não duplicar código, a parte
genérica de "banco SQLite seguro" sai do `diagnostico.db` para um módulo comum, usado pelos dois.

**Arquivos brutos:** últimos 20 **não preservados**, com limite de espaço configurável (proposta: 500 MB).
Capturas **preservadas** nunca são apagadas pela limpeza automática; aparecem no total de espaço usado.

## 3. Tratamento de falhas

| Situação | O que acontece |
|---|---|
| PresentMon ausente | A aba Jogos abre normalmente; mostra "Instalar PresentMon" e quais funções dependem dele (captura, FPS, travadas) |
| Sem internet / download interrompido / tempo esgotado | Apaga o parcial; oferece tentar de novo ou selecionar manualmente |
| Tamanho diferente, SHA diferente ou assinatura inválida | **Não executa nada**; apaga o arquivo baixado; explica o motivo (possível arquivo adulterado) |
| Antivírus bloqueia ou remove o arquivo | Detectado na verificação antes da captura; explica |
| App sem administrador | Captura indisponível, com o motivo; nada é alterado no Windows |
| Sessão ETW ocupada (sessão nossa que sobrou de uma queda) | Encerra só a sessão **com o nosso nome** e tenta de novo uma vez |
| Jogo não apresenta quadros (minimizado, launcher, menu de carregamento) | "Nenhum quadro capturado"; a captura fica **inconclusiva** (não é salva como resultado) |
| Jogo fecha durante a captura | Encerra; resultado **parcial**, com a duração real |
| PresentMon termina com erro, trava ou some | Vigia encerra; mensagem com o código; nada é inventado |
| CSV ausente, vazio, truncado ou com colunas inesperadas | Rejeitado ou parcial, conforme o caso; colunas desconhecidas → "versão incompatível" |
| Eventos perdidos indicados pelo PresentMon | Resultado marcado "dados incompletos" |
| Otimizador fechado no meio | O Job Object encerra o PresentMon; a próxima captura limpa a sessão órfã |
| Disco cheio / `jogos.db` com problema | O resultado aparece na tela; só não é guardado, com aviso; o resto do app segue |

## 4. Como medir o impacto do PresentMon nos jogos

O impacto em FPS não pode ser medido pelo próprio PresentMon, porque ele não se mede desligado. Por isso há
duas medições separadas.

**A. Custo de recursos (automático, em toda captura):** CPU (média, p95, pico), RAM e escrita em disco do
processo do PresentMon e do nosso app durante a captura. Fica gravado na própria captura, para que cada
resultado mostre o quanto custou.

**B. Efeito no FPS (protocolo assistido, uma vez por jogo/PC):**
- usa o **benchmark embutido de um jogo**, que mede o próprio FPS independentemente do PresentMon;
- rodadas alternadas **com e sem** captura (A-B-A-B-A-B: 3 de cada), mesma cena e configuração;
- compara o FPS que o **jogo** relatou: se a diferença ficar dentro da variação entre rodadas → "sem diferença
  mensurável"; senão, informa a diferença medida. Nada de "impacto zero" sem essa medição;
- *precisa de você:* um jogo seu com benchmark embutido, para rodar as 6 rodadas.

**C. Consumo por fase (relatório separado):** repouso (deve ficar igual à referência atual), durante a captura,
e processamento do CSV depois dela.

## 5. Testes (sem jogo real e sem alterar o Windows)

- **PresentMon falso** (um script que imita o console): escreve um CSV no formato v2, respeita `--timed`, e
  simula erro, travamento (testa o vigia), saída sem CSV, CSV truncado, colunas diferentes e eventos perdidos.
- **Download contra um servidor local** (127.0.0.1): arquivo correto, truncado, maior que o esperado, SHA errado,
  lento (tempo esgotado). Nenhum acesso à internet nos testes.
- Assinatura: arquivo sem assinatura e com assinatura de outro emissor são recusados.
- Estatísticas: FPS, lows, percentis e travadas conferidos contra valores calculados à mão; "NA"; várias
  swapchains.
- Retenção: limite de 20, limite de espaço, capturas preservadas intactas; remover só os arquivos do manifesto.
- `jogos.db`: as mesmas provas de integridade, migração e recuperação do `diagnostico.db`.
- Aba Jogos abrindo **sem** o PresentMon (no início da 5b).
- Teste real opcional (categoria leitura): se o PresentMon estiver instalado, captura o `dwm.exe` por 3 s.

## 6. Decisões pendentes

1. **Executável manual não listado** (assinado pela Intel, 2.x): aceitar com aviso, ou só os da lista validada?
2. **Limite de espaço** dos arquivos brutos: 500 MB?
3. **Download de validação:** no início da implementação, preciso baixar **uma vez** o `PresentMon-2.6.0-x64.exe`
   (0,9 MB, origem `github.com/GameTechDev/PresentMon/releases/tag/v2.6.0`) para conferir a assinatura da Intel e
   o SHA antes de fixá-los no código. Vou pedir sua autorização na hora, com esses dados.
4. **Jogo para o protocolo de impacto** (seção 4B): qual jogo seu tem benchmark embutido?

## 7. Implementação (13–14/12/2026) — o que mudou em relação ao plano

| Ponto | Plano | Implementado | Por quê |
|---|---|---|---|
| Formato do CSV | `--v2_metrics` | **sem** `--v2_metrics` (formato padrão da 2.6.0) | o README da 2.6.0 documenta os nomes do formato padrão (`MsBetweenPresents`, `MsCPUBusy`, `MsGPUBusy`, `DisplayedTime`...); o de `--v2_metrics` (2.3.0) usa outros nomes sem cabeçalho exato publicado. O leitor aceita os dois e os da 1.x |
| Sessão ETW que sobrou | encerrar a nossa e tentar de novo | `--stop_existing_session` com `--session_name OtimizadorW11` | opção documentada que faz exatamente isso, só para a sessão com o nosso nome |
| Eventos perdidos | indicados pelo PresentMon | procura no console por "lost/missed … events" (🧪) | o README não documenta como o PresentMon avisa; se aparecer, o resultado fica "dados incompletos" |
| Encerrar no vigia | encerra; se não sair, mata | `TerminateProcess` (encerrar = matar no Windows sem console compartilhado) | não há como mandar Ctrl+C a um console oculto de outro processo; a próxima captura limpa a sessão órfã |
| Versão de um executável manual fora da lista | "assinado pela Intel, versão 2.x" | versão "não identificada"; as colunas do CSV são conferidas em toda captura | o executável não tem VersionInfo e não o executamos só para perguntar a versão |
| Retenção | últimos 20 não preservados até o limite | idem, mas o **mais recente sempre fica** | é a captura que acabou de ser feita |
| Job Object | PresentMon dentro do job | idem; o processo entra no job logo após iniciar | o `subprocess` do Python não cria processos suspensos; o PresentMon de console não abre outros processos sem `--restart_as_admin` (que não usamos) |

Arquivos: `core/banco_seguro.py` (parte genérica, agora usada pelo `diagnostico.db` e pelo `jogos.db`),
`core/jogos/` (`presentmon.py`, `captura.py`, `csv_pm.py`, `estatisticas.py`, `registro.py`),
`tests/test_jogos.py` (categoria `jogos`), `tests/test_jogos_leitura.py` (categoria `leitura`),
`tests/presentmon_falso.py`.

Ainda pendente: seção 4B (protocolo com benchmark embutido — precisa de um jogo seu), seção 4C (relatório de
consumo por fase, junto com a tela da 5b) e o teste real opcional (`OTIMIZADOR_PRESENTMON=<caminho do exe>`,
como administrador).

## 8. Etapa 5b — aba Jogos (14/12/2026)

Implementada em `ui/pagina_jogos.py` + `core/jogos/comparacao.py`: PresentMon (instalar com confirmação, selecionar
arquivo, remover), escolha do jogo pelos processos que usam a GPU, duração 30/60/120 s, 10 s para voltar ao jogo,
cancelar, aviso sonoro no fim; resultado com números, gráfico do tempo de quadro (o maior de cada trecho, para
nenhuma travada sumir) com as travadas marcadas, hipótese do limitante com as alternativas, observações do monitor
nas travadas e custo da medição; histórico por jogo com "preservar"; comparação antes × depois de uma sessão do
Histórico só com capturas completas marcadas "mesma cena", mesma duração, ≥ 3 de cada lado e diferença acima de
max(3%, 2 × erro padrão), com aviso se o driver da GPU ou a versão do PresentMon mudaram.
Pendentes: teste real com o PresentMon (precisa de administrador) e o protocolo de impacto da seção 4B.
