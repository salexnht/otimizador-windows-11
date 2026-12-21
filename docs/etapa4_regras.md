# Etapa 4 — Regras inteligentes (proposta para revisão)

> Status: **em revisão**. A arquitetura e as 9 regras da primeira versão foram escolhidas (Parte G). Os limites estão
> na Parte H e o registro de decisões e resultados na Parte I, ambos aguardando aprovação. Nada foi implementado. Nenhuma regra altera o Windows: o motor só
> observa, conclui e explica. Aplicar continua sendo um clique seu, pelas abas que já existem.

---

## Parte A — Como o programa decide (vale para todas as regras)

### A1. Evidência antes de recomendação
Cada regra declara o que precisa para concluir algo. Uma leitura isolada nunca basta.

| Requisito | O que significa | Exemplo |
|---|---|---|
| **Duração** | a condição precisa se manter por um tempo mínimo | CPU ≥ 25% por 5 min seguidos, não 1 pico |
| **Recorrência** | precisa acontecer em ocasiões diferentes | em 3 sessões diferentes, em pelo menos 2 dias |
| **Contexto** | em que situação aconteceu | PC parado, jogando, uso geral |
| **Cobertura** | quanto tempo de dados existe | pelo menos 3 h de histórico nos últimos 7 dias |
| **Confiabilidade** | o sensor estava funcionando? | fonte "ativa", sem erro ou suspensão no período |

### A2. Observação × hipótese × problema confirmado (sempre mostrado)
Três níveis distintos, nunca misturados:

| Nível | O que é | Exemplo | Pode virar recomendação? |
|---|---|---|---|
| **Observação** | um fato medido, sem juízo | "CPU a 98% por 12 min enquanto o jogo X rodava" | não; só aparece na tela de detalhes |
| **Hipótese** | um padrão compatível com uma causa, mas com explicação alternativa plausível ou sem a evidência complementar | "a CPU *pode* estar limitando o jogo; também pode ser limite de FPS/V-Sync" | sim, como "vale verificar", sempre com a alternativa escrita |
| **Problema confirmado** | critério completo **e** evidência complementar que descarta as alternativas conhecidas | "o Windows marca o SSD como não saudável" | sim |

Situações à parte:
- **Não avaliado**: falta sensor ou permissão, e o programa diz o que falta.
- **Ainda observando**: a regra começou a ver algo, mas ainda faltam dados.

Cada regra declara o **nível máximo** que pode atingir (ver a tabela da Parte F). Exemplo: "CPU alta jogando" nunca passa de hipótese enquanto não houver medição de FPS e travadas (Etapa 5).

**PC funcionando bem:** quando nenhuma regra encontrar nada, a tela diz isso, por exemplo "Nenhum problema encontrado". Também mostra **o que foi verificado**, com quantas horas de dados, e **o que não pôde ser verificado** e por quê.

### A3. Contexto do PC (detectado, nunca suposto)
| Contexto | Como é detectado | Confiabilidade |
|---|---|---|
| **Parado** | sem teclado/mouse há ≥ 2 min (já medido) | alta |
| **Jogando** | processo usando a GPU de forma sustentada **e** instalado numa biblioteca de jogos (Steam, Epic, Xbox, GOG, EA, Ubisoft) | média; melhora na Etapa 5 com PresentMon |
| **Uso geral** | o resto | — |

CPU ou GPU a 100% **jogando** não é problema por si só. Isso só vira regra quando há outro sintoma junto, como temperatura no limite com o clock caindo.

### A4. Problema × manutenção × preferência
Toda recomendação tem um tipo, e cada tipo aparece numa seção própria:
- **Problema**: algo medido está prejudicando o PC, por exemplo pouca memória recorrente ou disco falhando.
- **Manutenção**: não atrapalha hoje, mas vai atrapalhar, por exemplo disco do sistema enchendo.
- **Preferência**: visual, privacidade, anúncios. **Nunca** é apresentada como ganho de desempenho.
- **Informativo**: algo útil de saber, sem ação necessária, por exemplo "a CPU é o limite neste jogo e isso é normal".

### A5. Benefício estimado com responsabilidade
- Nunca aparecem "FPS" ou "% de ganho" sem medição.
- O benefício é descrito com palavras e com a fonte do conhecimento, por exemplo "a Microsoft recomenda", "fabricante" ou "medido neste PC".
- Depois que você aplica algo mensurável, o programa **mede o antes e o depois** (A7) e passa a mostrar o resultado real.

### A6. Respeitar suas decisões
| Você faz | O que acontece |
|---|---|
| **Ignorar** (motivo opcional) | some da lista principal e vai para "Ignoradas", onde você pode consultar e reativar |
| As condições **mudam de forma relevante** depois de ignorar | volta **uma vez**, como "nova situação", mostrando o que mudou. "Relevante" é definido por regra; por exemplo, em R12 o espaço livre cai para menos da metade do que havia quando você ignorou, ou passa de 10% para menos de 5%. Ignorar de novo vale para essa nova situação |
| **Saúde do disco (R13)** | você pode **silenciar os avisos**, mas o problema **continua visível** na área de saúde do Armazenamento enquanto existir |
| **Adiar** | some por 7 dias e volta só se a evidência continuar |
| **Já resolvi** | o programa confere com os dados se o problema parou |

Nenhuma recomendação aparece em janela ou pop-up. Elas ficam numa aba "Recomendações" e o Dashboard mostra só um resumo, por exemplo "2 problemas, 1 manutenção".

### A7. Aprender com os resultados
1. Toda recomendação guarda **por que** foi feita: regra, evidências e números.
2. Se você aplicar a ação, o programa compara a **mesma métrica, no mesmo contexto**, antes e depois, com pelo menos X horas de cada lado. Por exemplo: CPU com o PC parado.
3. Resultado: **melhorou** / **sem diferença mensurável** / **piorou** / **dados insuficientes**.
4. "Sem diferença" ou "piorou" fica registrado junto com as **condições** (modelo do hardware, versão do Windows, contexto). A mesma recomendação **não volta** nessas condições.
5. "Piorou" também sugere desfazer, pelo Histórico que já existe.

### A8. Estabilidade em primeiro lugar
- Ganho pequeno ou incerto com risco à estabilidade: **não recomenda**.
- Itens que mexem em BIOS ou hardware: o programa só **orienta**, nunca faz.
- As regras originais continuam valendo. Rede, Xbox, Store, Windows Update e Defender são intocáveis, e os programas protegidos nunca entram em sugestão de desativar.

### A9. Como cada recomendação aparece
```
[PROBLEMA · provável]  Memória quase esgotada em uso normal
O que vimos:   memória comprometida ≥ 90% por 12 min (ter 18:10), 8 min (qua 21:40), 15 min (sex 20:05)
Nesses momentos: chrome.exe 6,1 GB · Discord 1,2 GB
O que sugerimos: fechar abas/programas pesados; se for o seu uso normal, considerar mais RAM
Risco: nenhum (nada é alterado)       Pode desfazer: não se aplica
O que não sabemos: não medimos se isso causou travadas (isso vem na Etapa 5)
```

---

## Parte B — Regras propostas

Legenda dos campos: **Condição** (duração / recorrência / contexto) · **Dados** · **Falsos positivos e como evitar** · **Recomendação** · **Risco** · **Não recomenda**.

### Memória

**R1 — RAM abaixo da velocidade do próprio módulo (perfil XMP/EXPO desligado?)** · tipo: Problema (provável)
- **Condição:** velocidade configurada < 97% da velocidade **do próprio módulo**, isto é, a maior entre a "nominal" do Windows e a do código do modelo. Precisa valer para todos os módulos.
- **Dados:** inventário (velocidade configurada, nominal, modelo do módulo).
- **Falsos positivos:**
  - o controlador de memória do processador não suporta a velocidade (comum com 4 pentes, DDR5 com 4 pentes, notebooks);
  - o perfil foi desligado de propósito por estabilidade;
  - o código do modelo não informa velocidade.
  - Como evitar: notebook → só informativo; 4 pentes DDR5 → informativo; sem velocidade do módulo → não avalia.
- **Recomendação:** conferir na BIOS se o XMP/EXPO está ligado, e testar estabilidade depois (o programa explica como).
- **Risco:** médio (instabilidade se o sistema não aguentar). O programa não mexe na BIOS.
- **Não recomenda:** subir acima da velocidade do módulo, nem trocar módulos "porque existem mais rápidos". **No seu PC (3200 = 3200): não aparece.**

**R2 — Memória insuficiente de verdade** · tipo: Problema
- **Condição:** memória comprometida ≥ 90% **ou** disponível < 10%, por ≥ 5 min seguidos, em ≥ 3 sessões em ≥ 2 dias diferentes.
- **Dados:** histórico (ram.commit, ram.uso), RAM disponível (o cache não conta), retrato dos processos nos momentos.
- **Falsos positivos:**
  - uma tarefa pesada pontual (render, máquina virtual);
  - o cache do Windows ("RAM cheia" que na verdade é cache).
  - Como evitar: exige recorrência e usa a memória disponível, nunca a "em uso".
- **Recomendação:** mostrar quem estava usando a memória nesses momentos. Se for o seu uso normal, informar que mais RAM ajudaria (sem indicar compra).
- **Risco:** nenhum.
- **Não recomenda:** "limpadores de RAM", desligar o arquivo de paginação, desligar a compressão de memória.

**R3 — Arquivo de paginação desativado ou pequeno demais** · tipo: Problema
- **Condição:** paginação desligada ou com tamanho fixo pequeno **e** R2 observada, ou memória comprometida ≥ 85% recorrente.
- **Dados:** configuração da paginação (leitura nova, só leitura), histórico de memória comprometida.
- **Falsos positivos:** paginação pequena num PC que nunca chega perto do limite. Por isso só recomenda com pressão de memória observada.
- **Recomendação:** deixar o Windows gerenciar o tamanho automaticamente.
- **Risco:** baixo; reversível.

### Processador

**R4 — CPU ocupada com o PC parado** · tipo: Problema (ou Informativo, se for o Windows)
- **Condição:** PC parado ≥ 2 min **e** CPU média ≥ 25% por ≥ 5 min, em ≥ 3 sessões.
- **Dados:** histórico + retrato dos processos no momento (leitura nova: guarda só os 5 maiores quando a condição se mantém).
- **Falsos positivos:** Windows Update, Defender, indexação e manutenção automática fazem isso de propósito → aparece como **Informativo**, com "é normal".
- **Recomendação:** identificar o programa. Se ele estiver na inicialização (aba Segura), sugerir avaliar.
- **Risco:** baixo.
- **Não recomenda:** desativar Update, Defender ou programas protegidos.

**R5 — Limitação térmica do processador** · tipo: Problema
- **Condição:** temperatura a ≤ 5 °C do limite **e** clock caindo ≥ 15% abaixo do máximo visto **e** CPU ≥ 70%, por ≥ 30 s, em ≥ 2 ocasiões.
- **Dados:** temperatura, limite térmico confiável e clock real (exigem administrador).
- **Falsos positivos:** processadores AMD Ryzen 7000/9000 trabalham perto de 95 °C **por projeto**. Temperatura alta sozinha não é problema; por isso exige o clock caindo junto.
- **Recomendação:** verificar resfriamento: pó, ventoinhas, curva das ventoinhas, pasta térmica. Nenhum ajuste de software.
- **Risco:** nenhum.
- **Sem administrador ou sem limite confiável:** "não avaliado", com o motivo.

**R6 — A CPU é o limite neste jogo** · tipo: Informativo (baixa certeza até a Etapa 5)
- **Condição:** contexto "jogando" **e** GPU < 70% **e** algum núcleo ≥ 95%, sustentado.
- **Falsos positivos:** limite de FPS ou V-Sync ligado também deixam a GPU ociosa. O programa diz isso.
- **Recomendação:** nenhuma ação. Explica que é normal em muitos jogos e que só a Etapa 5 (FPS) dirá se há travadas.
- **Por que existe:** para o programa **não** tratar "CPU alta jogando" como defeito, e explicar isso a você.

### Placa de vídeo

**R7 — GPU sem o driver do fabricante** · tipo: Problema (confirmado)
- **Condição:** placa física (código PCI NVIDIA/AMD/Intel) funcionando como "Adaptador de Vídeo Básico da Microsoft".
- **Dados:** inventário.
- **Falsos positivos:** praticamente nenhum. Adaptadores virtuais (Parsec etc.) já são reconhecidos e ficam de fora.
- **Recomendação:** instalar o driver pelo site oficial (link). O programa não instala drivers.

**R8 — GPU reduzindo velocidade por temperatura ou energia** · tipo: Problema
- **Condição:** motivo de redução "térmico" ativo por ≥ 30 s, em ≥ 2 ocasiões.
- **Dados:** NVIDIA: motivos de redução da NVML (leitura nova, oficial do driver). AMD/Intel: **não avaliado**, porque não há fonte confiável sem programas extras.
- **Falsos positivos:** redução por "ociosidade" ou "limite de energia" em uso leve é normal → ignorados.
- **Recomendação:** verificar resfriamento e fluxo de ar do gabinete.

**R9 — Jogo rodando na GPU integrada** (notebooks e PCs com duas GPUs) · tipo: Problema
- **Condição:** processo do contexto "jogando" usando a GPU integrada ≥ 50% por ≥ 2 min, com uma GPU dedicada parada.
- **Dados:** uso de GPU **por processo** (leitura nova, pelos mesmos contadores do Gerenciador de Tarefas).
- **Falsos positivos:** vídeo e navegador na integrada é o certo (economiza energia). Por isso só vale para jogos.
- **Recomendação:** em Configurações > Sistema > Tela > Elementos gráficos, escolher "Alto desempenho" para aquele jogo (o programa mostra o caminho).
- **Risco:** nenhum; reversível.

**R10 — Memória de vídeo (VRAM) no limite durante jogo** · tipo: Informativo (provável)
- **Condição:** VRAM ≥ 95% por ≥ 2 min no contexto "jogando", em ≥ 2 sessões.
- **Falsos positivos:** alguns jogos reservam toda a VRAM de propósito. Por isso é só informativo até a Etapa 5 cruzar com as travadas.
- **Recomendação:** se houver travadas, reduzir a qualidade de texturas naquele jogo.

**R11 — Driver de vídeo muito antigo** · tipo: Informativo
- **Condição:** driver com mais de 18 meses.
- **Falsos positivos:** driver antigo e estável é uma escolha legítima.
- **Recomendação:** só informa. **Não** recomenda atualizar "por atualizar"; só sugere se houver problema (R8) ou um jogo novo com falhas.

### Armazenamento

**R12 — Disco do sistema com pouco espaço** · tipo: Manutenção (Problema se < 5%)
- **Condição:** C: com < 10% livre **ou** < 15 GB livres, em 2 leituras com pelo menos 1 dia de diferença.
- **Falsos positivos:** queda temporária por download ou instalação; exigir 2 leituras evita isso.
- **Recomendação:** a aba Limpeza (mostrando quanto cada categoria liberaria) e as maiores pastas. Outros discos: só informativo.
- **Motivo real:** atualizações do Windows falham e a paginação fica sem espaço.

**R13 — Saúde do disco piorando** · tipo: Problema (prioridade máxima)
- **Condição:** qualquer um destes:
  - o Windows marca o disco como não saudável;
  - desgaste do SSD ≥ 90%;
  - erros de leitura/escrita **aumentando** entre leituras (comparação diária, leitura nova).
- **Dados:** saúde do Windows e contadores SMART (exigem administrador).
- **Falsos positivos:** discos USB e RAID costumam informar "desconhecido" → "não avaliado", nunca "problema".
- **Recomendação:** **fazer backup agora**. Esta é a única regra que pode reaparecer depois de ignorada (A6).

**R14 — TRIM desligado com SSD presente** · tipo: Manutenção
- **Condição:** TRIM desativado **e** pelo menos um SSD.
- **Recomendação:** reativar (é o padrão do Windows). Risco baixo; reversível; entraria como item novo na aba Segura.
- **Benefício:** mantém o desempenho do SSD ao longo do tempo. Não muda nada "na hora".

**R15 — Disco do sistema saturado** · tipo: Problema
- **Condição:** atividade do disco de C: ≥ 90% por ≥ 1 min, em ≥ 3 sessões, fora de instalações ou atualizações conhecidas.
- **Dados:** histórico + retrato dos processos.
- **Falsos positivos:** Windows Update, antivírus e indexação → Informativo.
- **Recomendação:**
  - identificar o programa responsável;
  - se o sistema estiver num **HD** (não SSD), explicar que essa é a mudança de hardware de maior efeito em lentidão geral, **sem prometer números**.

### Rede (só leitura, nunca altera nada de rede)

**R16 — Perda de pacotes ou instabilidade** · tipo: Problema
- **Condição:** perda > 1% ou jitter alto em ≥ 2 testes feitos **por você**, em ocasiões diferentes (os resultados passam a ser guardados).
- **Separação:**
  - perda até o **roteador** → problema na sua rede local (Wi-Fi ou cabo);
  - perda só até a **internet** → provedor.
- **Recomendação:**
  - rede local: cabo, Wi-Fi em 5 GHz, posição do roteador;
  - provedor: contatar o provedor.
- **Não recomenda:** ajustes de TCP, "otimizadores de ping", mudanças em serviços de rede.

**R17 — Cabo ou porta limitando a velocidade** · tipo: Problema (provável)
- **Condição:** placa com fio capaz de 1 Gbit/s ou mais (identificada pelo modelo) conectada a ≤ 100 Mbit/s.
- **Falsos positivos:** roteador ou switch antigo de 100 Mbit/s → o texto menciona as duas possibilidades.
- **Recomendação:** trocar o cabo (cat5e ou melhor) ou testar outra porta do roteador.

### Sistema

**R18 — Programas atrasando a inicialização do Windows** · tipo: Problema
- **Condição:** o próprio Windows registra o programa como causa de lentidão na inicialização em ≥ 2 inicializações (log oficial "Diagnostics-Performance", exige administrador).
- **Falsos positivos:** programas protegidos (Steam, Discord, G HUB, etc.) → só informa, nunca sugere desativar.
- **Recomendação:** avaliar tirar da inicialização (pela aba Segura, reversível).

**R19 — Reinício pendente** · tipo: Informativo
- **Condição:** ajustes no estado "aguardando reinício" no Histórico, ou o Windows Update aguardando reinício.
- **Recomendação:** reiniciar quando for conveniente; o efeito do que foi aplicado só vale depois.

**R20 — Plano de energia "Economia de energia" num PC de mesa** · tipo: Problema
- **Condição:** plano de economia ativo **e** sem bateria (desktop).
- **Falsos positivos:** notebook na bateria → é preferência, não aparece.
- **Recomendação:** plano Equilibrado (já existe na aba Segura).
- **Não recomenda:** "Desempenho máximo" ou "Alto desempenho" sem medição. Num desktop moderno a diferença costuma ser nula e o consumo sobe.

### Preferências (seção separada, nunca como desempenho)
Widgets, Copilot, anúncios, sugestões, ID de publicidade, busca na nuvem, transparência e animações. Aparecem como **"Preferências"**, com o que cada uma faz e **sem** prometer velocidade. Exceção possível: transparência e animações num PC com GPU integrada **e** uso de GPU alto medido na área de trabalho. Mesmo assim, como "provável", e com o resultado medido depois.

### O que o motor nunca vai recomendar
- Limpadores de RAM.
- Desativar Windows Update ou Defender.
- Ajustes de rede (TCP/Nagle etc.) e mudanças em serviços de rede, Xbox ou Store.
- Timer, HPET, "core parking" e outros ajustes sem efeito comprovado.
- Overclock, ou memória acima da especificação do módulo.
- Desativar programas protegidos.
- "Atualize tudo" ou "troque o hardware" sem evidência.

---

## Parte C — Dados novos necessários (todos só leitura)
| Leitura nova | Para quais regras | Custo esperado | Observação |
|---|---|---|---|
| Retrato dos 5 maiores processos quando uma condição se mantém | R2, R4, R15 | ~0,2 s, só no evento | guardado no metricas.db |
| Uso de GPU por processo | R9, contexto "jogando" | baixo (mesmos contadores do Gerenciador) | |
| Motivos de redução de clock da GPU (NVML) | R8 | ~0 ms | só NVIDIA; AMD/Intel = "não avaliado" |
| Contadores SMART diários | R13 | 1x por dia | exige administrador |
| Resultado dos testes de ping | R16 | — | só quando você clica |
| Configuração da paginação, reinício pendente, bateria | R3, R19, R20 | 1x por abertura | |
| Log de desempenho da inicialização | R18 | 1x por dia | exige administrador |

---

## Parte D — Decisões

### Já decididas (19/11/2026)
1. **Modo observação: aprovado, com condições.**
   - Opcional e **desligado por padrão**.
   - Duração escolhida por você: **15 min**, **1 h** ou **até desligar manualmente**.
   - **Sempre visível** enquanto está ativo: indicador na barra inferior e no título da janela, por exemplo "● Observando em segundo plano — 42 min restantes", com botão para parar.
   - Consumo **medido de verdade**, não prometido. O próprio app mede o seu custo e mostra a média e os picos.
   - Intervalos ajustados automaticamente: se o custo subir, o intervalo aumenta (o monitor já faz isso por fonte).
   - Se, mesmo assim, o consumo ficar acima do orçamento, a observação **pausa sozinha e avisa**.
   - Minimizado, grava só o necessário para as regras: histórico por minuto e contexto. Cartões e gráficos não são desenhados.
2. **Ignoradas: aprovado parcialmente.** As recomendações não insistem, mas voltam quando as condições mudam de forma relevante. A saúde do disco pode ter os avisos silenciados, mas continua visível no Armazenamento (ver A6).

### Pendentes
3. **Limites numéricos.** Antes de aprovar, cada limite precisa da **origem**, das **limitações** e das situações de **falso positivo**, considerando o hardware, o contexto e a duração. Isso será apresentado numa revisão própria.
4. **Regras da primeira versão:** decididas depois da revisão da tabela da Parte F.

## Parte F — Tabela-resumo das 20 regras

**Dados:**
- ✅ funciona com o que o app já coleta;
- 🟡 o sensor já existe, mas a leitura precisa passar a ser **guardada** ao longo do tempo;
- 🔴 precisa de **leitura nova** (sempre só leitura).

**Duas famílias de regras:**
- **Comportamento** (uso, temperatura, atividade): exigem duração **e** recorrência.
- **Estado** (configuração, inventário, saúde informada pelo Windows): é um fato, não um comportamento. Mesmo assim, precisa ser **confirmado em 2 aberturas do app**, para descartar uma leitura errada momentânea.

| # | Regra | Ativa quando | Evidência exigida | Falso positivo principal | Ação sugerida (risco) | Nível máx. | Dados |
|---|---|---|---|---|---|---|---|
| R1 | RAM abaixo da velocidade do módulo | configurada < 97% da do próprio módulo, em todos | estado, 2 aberturas | controlador da CPU não suporta (4 pentes, DDR5×4, notebook); desligado por estabilidade | conferir XMP/EXPO na BIOS; app não mexe (médio: instabilidade) | Hipótese | ✅ |
| R2 | Memória insuficiente | comprometida ≥ 90% ou disponível < 10% | ≥ 5 min seguidos, ≥ 3 sessões, ≥ 2 dias | tarefa pesada pontual; cache confundido com uso (usa "disponível") | mostrar quem usa; se for uso normal, mais RAM ajudaria (nenhum) | Confirmado | 🟡 detecção já possível · 🔴 "quem usava" (retrato de processos) |
| R3 | Paginação desligada/pequena | paginação off ou fixa pequena **e** pressão de memória (R2 ou ≥ 85% recorrente) | a mesma de R2 | paginação pequena num PC que nunca chega no limite (por isso exige pressão) | deixar o Windows gerenciar (baixo, reversível) | Confirmado | 🔴 configuração da paginação |
| R4 | CPU ocupada com o PC parado | parado ≥ 2 min e CPU média ≥ 25% | ≥ 5 min, ≥ 3 sessões | Update, Defender, indexação → vira Informativo | identificar o programa; avaliar a inicialização (baixo) | Confirmado (o fato) · Hipótese (a causa) | 🟡 "parado" não é gravado hoje · 🔴 retrato de processos |
| R5 | Limitação térmica da CPU | ≤ 5 °C do limite + clock −15% + CPU ≥ 70% | ≥ 30 s, ≥ 2 ocasiões | Ryzen 7000/9000 a 95 °C por projeto (por isso exige o clock caindo) | verificar resfriamento (nenhum) | Confirmado | 🟡 temperatura já gravada; clock e limite não · exige admin · sem limite confiável = não avaliado |
| R6 | A CPU é o limite no jogo | jogando + GPU < 70% + um núcleo ≥ 95% | sustentado, ≥ 2 sessões | limite de FPS/V-Sync; jogo em menu ou carregando | nenhuma; explica que é normal | **Hipótese** (até a Etapa 5) | 🔴 contexto "jogando" |
| R7 | GPU sem driver | placa NVIDIA/AMD/Intel como "Adaptador Básico da Microsoft" | estado, 2 aberturas | quase nenhum (virtuais já separados) | instalar o driver pelo site oficial (baixo) | Confirmado | ✅ |
| R8 | GPU reduzindo clock por temperatura | motivo "térmico" informado pelo driver | ≥ 30 s, ≥ 2 ocasiões | redução por ociosidade/energia em uso leve (ignorada) | verificar resfriamento (nenhum) | Confirmado | 🔴 motivos da NVML · só NVIDIA (AMD/Intel = não avaliado) |
| R9 | Jogo na GPU integrada | jogo usa a integrada ≥ 50% com a dedicada parada | ≥ 2 min, ≥ 2 sessões | vídeo/navegador na integrada é o certo (só vale para jogos) | Windows > Elementos gráficos > Alto desempenho (baixo, reversível) | Confirmado | 🔴 uso de GPU por processo |
| R10 | VRAM no limite | VRAM ≥ 95% jogando | ≥ 2 min, ≥ 2 sessões | jogos que reservam toda a VRAM de propósito | se houver travadas, reduzir texturas | **Hipótese** | 🟡 VRAM não é gravada · 🔴 contexto "jogando" |
| R11 | Driver de vídeo antigo | driver com mais de 18 meses | estado, 2 aberturas | driver antigo estável é escolha legítima | só informa | Observação | ✅ |
| R12 | C: com pouco espaço | < 10% ou < 15 GB livres | 2 leituras com ≥ 1 dia de intervalo | download ou instalação temporária | aba Limpeza + maiores pastas (limpeza não tem desfazer) | Confirmado | 🟡 guardar a leitura diária |
| R13 | Saúde do disco | Windows "não saudável", desgaste ≥ 90% ou erros aumentando | estado, 2 aberturas; erros: comparação entre dias | USB/RAID informam "desconhecido" (= não avaliado) | **fazer backup agora** | Confirmado | ✅ saúde e desgaste (desgaste exige admin) · 🟡 "erros aumentando" |
| R14 | TRIM desligado | TRIM off + algum SSD | estado, 2 aberturas | quase nenhum | reativar (padrão do Windows; baixo, reversível) | Confirmado | ✅ |
| R15 | Disco do sistema saturado | atividade do C: ≥ 90% | ≥ 1 min, ≥ 3 sessões | Update, antivírus, indexação, cópia grande | identificar o programa; se for HD, explicar SSD sem prometer números | Confirmado (o fato) · Hipótese (a causa) | 🟡 atividade já gravada · 🔴 retrato de processos |
| R16 | Perda de pacotes/instabilidade | perda > 1% ou jitter alto | ≥ 2 testes feitos por você, em ocasiões diferentes | teste durante download pesado (o app avisa se havia tráfego) | local: cabo/5 GHz/roteador · provedor: contatar | Confirmado | 🟡 guardar os resultados dos testes |
| R17 | Cabo limitando a velocidade | placa de ≥ 1 Gbit/s conectada a ≤ 100 Mbit/s | estado, 2 aberturas | roteador/switch de 100 Mbit/s; modelo não reconhecido (= não avaliado) | trocar o cabo ou a porta (nenhum) | Hipótese | ✅ |
| R18 | Programa atrasando a inicialização | o log oficial do Windows aponta o programa | ≥ 2 inicializações | programas protegidos (só informa) | avaliar tirar da inicialização pela aba Segura (baixo, reversível) | Confirmado | 🔴 log Diagnostics-Performance · exige admin |
| R19 | Reinício pendente | ajuste aguardando reinício, ou o Windows Update aguardando | estado | — | reiniciar quando for conveniente | Confirmado | ✅ ajustes · 🔴 aviso do Windows Update |
| R20 | Economia de energia num desktop | plano de economia + sem bateria | estado, 2 aberturas | notebook (é preferência, não aparece) | plano Equilibrado (baixo, reversível) | Confirmado | ✅ |

**Resumo por dados:**
- **Prontas com os dados atuais (6):** R1, R7, R11, R14, R17, R20, mais parte de R13 e de R19.
- **Só precisam guardar leituras que já existem (2 inteiras e partes de 4):** R12 e R16 por inteiro; R2 (detecção), R5 (clock), R13 (erros) e R15 (atividade) em parte.
- **Dependem de leituras novas:**
  - **retrato de processos:** R2, R4 e R15 (o "quem");
  - **contexto "jogando" / GPU por processo:** R6, R9, R10;
  - **NVML:** R8;
  - **configuração da paginação:** R3;
  - **log de inicialização:** R18;
  - **Windows Update:** R19.

## Parte G — Fases e correções aprovadas (19/11/2026)

**Primeira versão (9 regras):**
- R1 (hipótese)
- R2 (separando pressão de memória de falta de RAM física)
- R7
- R11 (só informação)
- R12
- R13 (prioridade máxima, sem alarmismo)
- R14 (estado por unidade)
- R19
- R20 (preferência/oportunidade)

**Segunda fase:** R3, R4, R5, R6, R8, R9, R10, R15, R16, R18. Mais tarde: R17, só como hipótese.

**Correções registradas:**
- **R5:** queda de clock **não** confirma limitação térmica, porque também pode vir de limite de potência ou de corrente, ou do comportamento normal de boost. "Confirmado" só com um **indicador térmico explícito** da plataforma. Sem ele, o máximo é hipótese.
- **R13:** condição crítica informada pelo Windows ou pelo SMART aparece **imediatamente**, sem esperar 2 aberturas. A confirmação vale só para os itens comuns.
- **R14:** separar "TRIM habilitado no Windows" de "TRIM funcionando de fato em cada SSD".
- **R16:** perda até um destino externo **não** culpa o provedor sozinha. Servidores e roteadores descartam ping de propósito, e o próprio teste tem limites. Para o provedor, o máximo é hipótese.
- **R17:** sempre hipótese ("limitação da conexão"), nunca "cabo defeituoso".
- **R20:** preferência ou oportunidade de configuração. Nunca diz que prejudica o desempenho.

---

## Parte H — Revisão dos limites das 9 regras da primeira versão

**Origem de cada limite:**
- 📘 **documentado:** Microsoft, fabricante ou especificação, com fonte;
- 🧪 **heurística nossa:** escolha de projeto, ajustável, validada nos testes e nos dados. **Não** é apresentada como verdade técnica.

Regra geral: **sem evidência suficiente → "não avaliado" ou "ainda observando", nunca um diagnóstico.**

### R1 — RAM abaixo da velocidade do módulo (máx.: hipótese)
| Limite | Origem | Justificativa | Falsos positivos | Sem evidência suficiente |
|---|---|---|---|---|
| configurada < **97%** da referência | 🧪 | margem para arredondamento (DDR4-2666 = 2666,67 MT/s) e diferenças de leitura do BIOS; abaixo de 3% não há ganho que justifique mexer na BIOS | — | — |
| referência = **o módulo mais lento** do conjunto | 📘 (todos os módulos trabalham na velocidade do mais lento) | **correção:** hoje cada módulo é comparado com a sua própria velocidade; num conjunto misto isso daria um alarme falso | — | — |
| unidade da velocidade | 📘 a Microsoft documenta "MHz", mas o Windows 11 recente informa MT/s | valor ≈ metade do esperado = possível leitura em MHz (DDR) | interpretar a unidade errado | **unidade ambígua → não avaliado** |
| plataforma | 📘 só tabelas oficiais dos fabricantes (como fizemos com o limite térmico) | 4 módulos, DDR5 com 2 por canal e notebooks têm velocidades oficiais menores | controlador não suporta; perfil desligado por estabilidade | sem tabela oficial → o texto cita a possibilidade, não conclui |

Sem velocidade do módulo (código sem velocidade e "nominal" ausente): **não avaliado**. No seu PC: 3200 = 3200 → nada.

### R2 — Memória: duas conclusões diferentes
**R2a — Pressão de memória comprometida** (o sistema perto do limite de memória que pode prometer aos programas):
| Limite | Origem | Justificativa | Falsos positivos | Sem evidência suficiente |
|---|---|---|---|---|
| comprometida ≥ **90%** do limite **do momento** | 🧪 | a 100% os programas falham ao pedir memória. Com paginação automática o limite **cresce**: até 3× RAM ou 4 GB, o que for maior, limitado a 1/8 do disco (📘 Microsoft). Por isso usamos o limite lido na hora | máquinas virtuais e programas que reservam muito sem usar | — |
| ≥ **5 min** seguidos, ≥ **3 sessões** em ≥ **2 dias** | 🧪 | descarta picos (abrir um jogo, compilar) | tarefa pesada rara | **< 3 h de dados em 7 dias → ainda observando** |

**R2b — Falta de RAM física** (pouca memória livre **e** o Windows tendo de buscar dados no disco):
| Limite | Origem | Justificativa | Falsos positivos | Sem evidência suficiente |
|---|---|---|---|---|
| disponível < **10% da RAM e** < **2 GB** | 🧪 | o menor dos dois: em 64 GB, 10% = 6,4 GB livres não é falta; em 8 GB, 0,8 GB já é pouco. "Disponível" já inclui o cache reaproveitável | cache é tratado corretamente; um processo enorme pontual | — |
| evidência complementar: leitura de páginas do disco **acima da linha de base do próprio PC** | 🧪 (contador oficial do Windows "Memory\Pages Input/sec") | é o que separa "memória cheia, mas tudo bem" de "falta RAM de verdade" | antivírus, indexação e programas abrindo também leem páginas | **sem esse contador: máximo hipótese** |

⚠ A R2b só chega a "confirmado" com **uma leitura nova pequena** (esse contador, na mesma fonte de RAM, custo ~0). Sem ela, a R2b fica como hipótese. *Decisão sua.*

Não usamos o limite de "memória baixa" do próprio Windows: não encontrei documentação oficial do valor.

### R7 — GPU sem driver do fabricante (máx.: confirmado)
| Limite | Origem | Justificativa | Falsos positivos | Sem evidência suficiente |
|---|---|---|---|---|
| placa com código PCI NVIDIA (10DE), AMD (1002) ou Intel (8086) usando o "Adaptador de Vídeo Básico da Microsoft" | 📘 códigos do PCI-SIG; o adaptador básico é o driver genérico do Windows | um fato, não uma estimativa | logo após instalar ou atualizar um driver (adaptador básico temporário) | inventário falhou → **não avaliado** |
| confirmado em **2 aberturas** e **sem** reinício pendente (R19) | 🧪 | evita o momento de troca de driver | — | — |

### R11 — Idade do driver de vídeo (máx.: observação; sem recomendação)
| Limite | Origem | Justificativa | Falsos positivos | Sem evidência suficiente |
|---|---|---|---|---|
| > **18 meses** | 🧪 **sem base técnica documentada** | só para dar contexto; driver antigo e estável é escolha legítima | drivers genéricos do Windows trazem datas fixas antigas, que não são a data real (a confirmar na implementação) | sem data → não mostra nada |

Proposta alternativa: **sem limite nenhum**. A aba de vídeo mostra a idade do driver e pronto. *Decisão sua.*

### R12 — Pouco espaço no C: (máx.: confirmado)
| Limite | Origem | Justificativa | Falsos positivos | Sem evidência suficiente |
|---|---|---|---|---|
| **Manutenção: < 20 GB livres** | 🧪 ancorada em 📘 | a paginação automática cresce sob pressão (até 3× RAM / 1/8 do disco) e o despejo de memória após uma falha pode usar o disco até sobrar 1 GB (📘 Microsoft). As atualizações precisam de vários GB, mas a Microsoft **não publica um número fixo** | download ou instalação temporária | — |
| **Problema: < 10 GB livres** | 🧪 | nessa faixa, atualizações e crescimento da paginação têm chance real de falhar | — | — |
| porcentagem livre | — | **deixa de ser gatilho** (10% de 2 TB = 200 GB livres, não é problema); vira só contexto para SSDs | — | — |
| confirmação: 2 leituras com ≥ **1 dia** (manutenção) ou ≥ **1 hora** (problema) | 🧪 | descarta quedas temporárias | — | 1 leitura só → **ainda observando** |
| sai do aviso só acima do limite **+ 5 GB** | 🧪 | evita o aviso piscar perto do limite | — | — |
| volta depois de ignorada: livre < **metade** do valor de quando você ignorou, **ou** passou de Manutenção para Problema | 🧪 (pedido seu) | "mudança relevante" | — | — |

### R13 — Saúde do disco (prioridade máxima; máx.: confirmado)
| Nível | Condição | Origem | Mostra quando | Observação |
|---|---|---|---|---|
| **Crítico** | Windows: saúde "Não saudável" ou "falha prevista"; desgaste ≥ **100%** | 📘 a Microsoft define que 100% = limite estimado de desgaste atingido | **na hora** (sem esperar 2 aberturas); relê em 60 s só para registrar se se repetiu | texto sem alarmismo: "o Windows informa que este disco pode falhar; faça backup dos arquivos importantes. Isso não quer dizer que ele vai falhar hoje" |
| **Atenção** | Windows: "Aviso"; desgaste ≥ **90%**; erros **não corrigidos** aumentando de um dia para o outro | 📘 estado e desgaste · 🧪 margem de 90% | estado: na hora · erros: comparação diária | **correção:** usar erros *não corrigidos*, não o total (erros corrigidos são normais, sobretudo em HD) |
| **Não avaliado** | USB/RAID ("desconhecido"), desgaste vazio (📘 a documentação mostra que pode vir vazio), sem administrador para os contadores | — | — | a saúde do Windows funciona sem admin; os contadores precisam |

- **Temperatura do disco:** é mostrada, mas **não gera alerta** (não há limite confiável por modelo, mesma regra da CPU).
- **Silenciar:** silencia só os **avisos**. O problema continua na área de saúde do Armazenamento enquanto existir. Se piorar (Aviso → Não saudável, ou desgaste +5 pontos), avisa de novo.

### R14 — TRIM, separado em três verificações
| Verificação | Condição | Origem | Nível máx. | Sem evidência |
|---|---|---|---|---|
| **a. Habilitado no Windows** | TRIM desligado para NTFS ou ReFS (lido separadamente) **e** algum SSD | 📘 configuração oficial do Windows | **confirmado** | — |
| **b. O Windows reconhece o SSD** | modelo de SSD, mas o Windows classifica como HD ou "não especificado" (aí ele não faz o TRIM periódico) | 📘 tipo de mídia do Windows | hipótese | tipo desconhecido → não avaliado |
| **c. Funcionando por unidade** | nenhum registro de "retrim" daquela unidade nos últimos **30 dias**, com a otimização agendada ligada | 🧪 30 dias sobre a agenda **semanal** padrão (o PC pode ficar dias desligado). O evento de retrim (ID 258) só está descrito em fóruns → **confirmar neste PC antes de usar** | hipótese | log indisponível → só a verificação "a" |
| **d. Externos USB** | adaptadores USB muitas vezes não repassam TRIM; o Windows registra "não suportado" | comunidade (evento 264), a confirmar | informativo | — |

### R19 — Reinício pendente (máx.: confirmado)
| Fonte | Origem | Falsos positivos | Uso |
|---|---|---|---|
| ajustes do app "aguardando reinício" (Histórico V2) | fato nosso | nenhum | sim |
| Windows Update: chave "RebootRequired" (temporária, apagada ao reiniciar) | 📘 Microsoft (blog técnico arquivado) | a chave pode ficar presa em casos raros | sim, mostrando "desde quando" |
| manutenção de componentes: "RebootPending" | 📘 só existe quando há reinício pendente | — | sim |
| "PendingFileRenameOperations" | — | **antivírus escrevem nela o tempo todo** | **não usado** |

Se o aviso continuar **depois** de um reinício (o PC está ligado há menos tempo do que o aviso existe): "o Windows ainda indica reinício pendente; pode ser um aviso preso". O app **nunca** apaga essas chaves: é só leitura do Windows Update.

### R20 — Modo de economia num PC de mesa (preferência/oportunidade; nunca "problema")
| Limite | Origem | Falsos positivos | Sem evidência |
|---|---|---|---|
| plano "Economia de energia" **ou** modo de energia do Windows 11 em "Melhor eficiência energética" | 📘 a Microsoft descreve esse modo como "reduz o consumo limitando a atividade em segundo plano" | escolha intencional → por isso é preferência | — |
| PC **sem bateria** | 📘 o Windows informa se há bateria | **no-break USB aparece como bateria** → nesse caso não mostra (lado seguro) | não dá para saber → não mostra |

- **Texto:** "Seu PC está em modo de economia. Se foi intencional, está tudo certo. No modo Equilibrado o Windows libera mais desempenho quando necessário."
- **Benefício:** nenhum prometido. Sem número de ganho.

---

## Parte I — Registro de decisões, resultados e mudanças de condição

### I1. Onde guardar: banco SEPARADO, sem tocar no Histórico V2
- **`data/diagnostico.db`** (novo): achados, evidências, suas decisões e resultados.
- **`historico.db` não muda:** nenhuma tabela nova, nenhuma migração. Ele continua a única fonte da verdade sobre **o que foi alterado no Windows**.
- **Ligação entre os dois:** quando você aplica algo a partir de uma recomendação, a aplicação passa pelo caminho que já existe (sessões do Histórico V2) com a origem preenchida, por exemplo "Recomendação R14 #12". O diagnostico.db guarda só a referência (número da sessão). Isso já é suportado hoje.
- **Se o diagnostico.db falhar,** o app e o Histórico continuam funcionando (degradação independente). O arquivo danificado é **guardado, não apagado**, e recriado. Há cópias de rotina, como no Histórico, porque suas decisões ("ignorar") também são dados seus.
- **Simulação:** só em memória. **Testes:** pasta isolada (padrão atual).

### I2. O que é guardado
| Tabela | Conteúdo | Regra de escrita |
|---|---|---|
| **achados** | regra, versão da regra, **objeto** (disco pelo número de série, volume pelo identificador do Windows, não pela letra), nível (observação/hipótese/confirmado), primeira e última vez, situação (ativo/resolvido), **evidências** (números, período, sensores e cobertura) e **condições** (hardware, versão do Windows, contexto) | atualiza o estado; o histórico de mudanças vai para "eventos" |
| **eventos** | cada mudança de um achado: apareceu, mudou de nível, piorou, resolveu, voltou | **só acrescenta, nunca apaga** (auditável) |
| **decisoes** | suas ações: ignorar, adiar, silenciar, reativar, "já resolvi" + motivo + **retrato das evidências no momento** | só acrescenta |
| **acoes** | quando você aplica algo a partir de uma recomendação: sessão do Histórico, o que se espera mudar e qual métrica observar | só acrescenta |
| **resultados** | antes e depois (mesma métrica, mesmo contexto, horas de dados de cada lado) e o veredito | só acrescenta |
| **aprendizado** | "não recomendar R… nestas condições" (gerado por "sem efeito" ou "piorou") | pode ser desfeito por você |

### I3. Mudança relevante (quando algo ignorado pode voltar)
Cada regra define como comparar o **retrato de quando você ignorou** com o estado atual:
- **R12:** espaço livre < metade, ou passou de Manutenção para Problema.
- **R2:** o número de episódios por semana **dobrou**, ou passou de pressão (R2a) para falta física (R2b).
- **R13:** piorou de nível ou desgaste +5 pontos (só os avisos; a área de saúde mostra sempre).
- **R1, R7, R11, R14, R19, R20** (regras de estado): voltam só se o problema tinha sido **resolvido e reapareceu**, por exemplo o TRIM desligado de novo.
- **Hardware trocado** (outro disco, outra GPU, outros módulos): é **outro objeto**, então vira um achado novo, sem herdar o "ignorar" do anterior.
- **Volta uma vez só** e explica o que mudou.

### I4. Resultados: honestos com o que dá para medir
Nas 9 regras da primeira versão, quase nada é um "ajuste de desempenho". Por isso o veredito usa estes tipos:
- **Corrigido (verificado):** o estado mudou de fato, por exemplo o TRIM ligado e um retrim registrado depois, ou espaço liberado medido.
- **Efeito no desempenho não medido:** é dito com essas palavras, por exemplo na R20.
- **Melhorou / sem diferença mensurável / piorou:** só quando há métrica comparável, com dados suficientes antes e depois no mesmo contexto. É o mecanismo que a segunda fase vai usar para valer.
- **Dados insuficientes:** quando faltam horas de observação.

### I5. Testes previstos para a primeira versão
- Cada limite testado **nos dois lados** (logo abaixo e logo acima), com dados simulados.
- PCs simulados: 4 GB, 8 GB e 64 GB de RAM; Intel e AMD; HD, SSD SATA, NVMe e USB; desktop, notebook e desktop com no-break.
- Cenários:
  - "nenhum problema": a tela deve dizer que está tudo bem e o que foi verificado;
  - "falta de dados": deve dizer o que falta;
  - ignorar, piorar e voltar uma vez;
  - silenciar a R13 continuando visível;
  - diagnostico.db danificado sem afetar o Histórico.
- Garantia de que o motor **não escreve** nada no Windows (trava dos testes) nem no historico.db.

---

## Parte E — Expectativa honesta para o seu PC
Pelo que já foi medido (RAM 3200 = 3200, SSDs saudáveis, TRIM ligado, driver NVIDIA recente, rede a 1 Gbit/s), o mais provável é que o motor encontre **pouca coisa ou nada**. Isso é o comportamento correto: um PC bem configurado não deve receber recomendações inventadas.
