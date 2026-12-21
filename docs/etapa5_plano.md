# Etapa 5 — Jogos: FPS, tempo de quadro e travadas (plano para aprovação)

> Status: **proposta**. Nada implementado. Mesmas regras das etapas anteriores: medir antes de concluir,
> observação × hipótese × confirmado, nada aplicado sem confirmação, testes sem mexer no Windows.

## 1. O que verifiquei sobre o PresentMon (limites primeiro, como você pediu)

| Ponto | O que encontrei | Fonte |
|---|---|---|
| Versão atual | 2.6.0 (setembro de 2026), da Intel, código aberto | página de releases do projeto |
| Licença | MIT (uso e redistribuição permitidos, mantendo o aviso de copyright) | repositório oficial |
| Permissão | precisa de **administrador** ou do grupo "Performance Log Users"; sem isso a captura falha | README principal do projeto |
| Como mede | eventos ETW do Windows (o mesmo sistema de rastreamento do Gerenciador de Tarefas): **não injeta nada no jogo** | README |
| Captura por programa | `--process_name` / `--process_id`, `--timed N` + `--terminate_after_timed`, `--output_file`, `--session_name` (sessão própria para não brigar com outras ferramentas) | README do console |
| Colunas úteis (v2) | `MsBetweenPresents` (tempo entre quadros), `MsBetweenDisplayChange` e `DisplayedTime` (o que chegou à tela; "NA" se o quadro não foi exibido), `MsCPUBusy` / `MsGPUBusy` (trabalho de CPU e GPU por quadro), `MsAnimationError` (irregularidade percebida), `MsUntilDisplayed`, `PresentMode`, `AllowsTearing`, `SyncInterval` | README do console |
| **Não documentado** | compatibilidade com anti-cheat, custo da captura no jogo, comportamento com geração de quadros (DLSS-FG/AFMF) e VRR, jogos com várias swapchains | — vamos **medir** o custo e tratar o resto como desconhecido |

Consequências para o projeto:
- O PresentMon **continua opcional**. Sem ele, a aba de jogos diz o que falta; o resto do app não muda.
- Como usa ETW e não injeta código, o risco com anti-cheat é baixo **em princípio**, mas isso **não é
  documentado**. O app vai avisar e não vai prometer compatibilidade.
- O exe já roda como administrador, então a permissão não é um obstáculo no uso normal.

## 2. Decisões para você

1. **Como obter o PresentMon** (o app nunca baixa nada sozinho):
   - **(a) recomendado:** você baixa o executável de console na página oficial de releases e coloca em
     `ferramentas\`; o app confere a **assinatura digital da Intel** antes de executar e recusa se não bater;
   - (b) eu baixo para você a versão oficial, com sua autorização explícita (nome, origem e tamanho antes).
2. **Duração padrão da captura:** 60 s (opções 30 / 60 / 120 s). Só sob demanda, nunca em segundo plano.
3. **Arquivos brutos (CSV):** guardar os últimos 20 (para conferência) ou só o resumo?

## 3. O que seria feito (dividido em 5a e 5b, como na Etapa 4)

### 5a — Captura e números (sem tela nova)
- **Integração segura:** localizar o PresentMon, conferir assinatura e versão, rodar com sessão própria,
  tempo limite e encerramento garantido; falha → mensagem clara, nunca trava o app.
- **Cálculos próprios a partir do CSV** (definições escritas e testadas):
  - FPS médio = quadros ÷ tempo; **1% low / 0,1% low** = FPS equivalente aos percentis 99 / 99,9 do tempo
    de quadro (definição explícita, porque cada ferramenta usa uma diferente);
  - tempo de quadro p50 / p95 / p99 e quadros **apresentados × exibidos** (descartados);
  - **travada** = quadro com tempo > 2× a mediana móvel **e** > mediana + 8 ms (🧪 heurística, ajustável),
    contando quantas, quando e de quanto;
  - indício de limitante: comparar `MsCPUBusy` × `MsGPUBusy` com o tempo de quadro → **no máximo
    hipótese** ("a GPU parece ser o limite nesta cena"), com as explicações alternativas escritas
    (limite de FPS, V-Sync, menu/carregamento).
- **Correlação com o monitor:** em cada travada, o que CPU, GPU, disco e memória faziam naquele segundo →
  apresentado como **observação**, nunca como causa.
- **Contexto "jogando"** (pendente da Etapa 4): uso de GPU por processo (contadores do Windows) + pastas de
  bibliotecas de jogos. Destrava as regras R6, R9 e R10, que serão propostas **separadamente** para aprovação.
- **Banco separado** (`jogos.db`): resumo de cada captura (jogo, duração, números, versão do driver,
  condições). Falha nele não afeta os outros bancos.
- **Testes:** CSVs sintéticos no formato real (quadros normais, travadas, quadros não exibidos, "NA",
  várias swapchains, CSV vazio/corrompido), PresentMon ausente/sem assinatura/sem permissão/sessão ocupada,
  e um teste de leitura real opcional capturando o `dwm.exe` por 3 s (só se o PresentMon estiver presente).

### 5b — Tela e acompanhamento
- Aba **Jogos**: escolher o jogo (lista dos processos usando a GPU), duração, "Medir"; resultado com
  gráfico de tempo de quadro com as travadas marcadas, números e interpretação em três níveis.
- **Comparações antes/depois só honestas:** só entre capturas do mesmo jogo, marcadas por você como
  "mesma cena/benchmark", com pelo menos 3 capturas de cada lado e a variação mostrada; caso contrário,
  "inconclusivo". (Benchmarks controlados ficam para a Etapa 6.)
- Integração com Recomendações: ações que tenham métrica de jogo passam a ter comparação de desempenho.

## 4. Consumo (medido separadamente, como você pediu)
- Repouso: inalterado (nada roda sem você clicar em "Medir").
- **Durante a captura:** CPU e RAM do PresentMon **e** do app, e se o FPS do jogo muda com a captura
  ligada × desligada (medido, não suposto).
- Processamento do CSV depois da captura.

## 5. Correção registrada (consumo da Etapa 4)
O custo da coleta do diagnóstico foi informado como "31–47 ms de CPU", mas isso contava só o processo do app.
Medido com os processos auxiliares: o **PowerShell** usa ~65% de um núcleo por ~4 s, uma vez na abertura (e
em "Verificar agora" ou quando o cache expira). Não muda nada agora; fica registrado.
