# Etapa 4a — exemplos de diagnósticos (dados SIMULADOS)

Gerado pelo motor real com PCs da `tests/fabrica_pcs.py`. Nada foi lido nem alterado no Windows.

## 1. PC gamer saudável (parecido com o seu)

> Nenhum problema encontrado. 9 verificação(ões) sem achados.

**[INFORMAÇÃO · Observação] Driver de NVIDIA GeForce RTX 5070: 2 mês(es)**

O que vimos:
- Versão 32.0.16.1692 de 03/09/2026 _(📏 medido)_

O que não sabemos: A idade sozinha não indica problema: drivers antigos e estáveis são uma escolha legítima. Não há recomendação automática de atualizar.

---

Saúde do armazenamento: KINGSTON SFYRS1000G — Saudável (informado pelo Windows); CT1000BX500SSD1 — Saudável (informado pelo Windows)

## 2. Nada pôde ser lido (WMI quebrado, sem histórico)

> Não há evidência suficiente para recomendar nenhuma mudança. 10 regra(s) com partes não avaliadas (veja o motivo de cada uma).

Não avaliado:
- R1: inventário indisponível: OSError: simulado — leitura falhou
- R2a: histórico de memória indisponível: OSError: simulado — leitura falhou
- R2b: histórico de memória ou total de RAM indisponível
- R7: inventário indisponível
- R11: inventário indisponível
- R12: lista de unidades indisponível: OSError: simulado — leitura falhou
- R13: não foi possível ler a saúde dos discos: OSError: simulado — leitura falhou
- R14: lista de discos indisponível: OSError: simulado — leitura falhou
- R19: não foi possível ler os ajustes pendentes nem o estado do Windows Update
- R20: plano de energia indisponível: OSError: simulado — leitura falhou

## 3. Notebook de 8 GB com pouca memória de verdade

> 2 recomendação(ões).

**[PROBLEMA · Problema confirmado] Falta de RAM física**

A memória disponível ficou muito baixa várias vezes.

O que vimos:
- Pouca memória disponível: 0,3 GB livres por 12 min (17/11 18:30); 0,3 GB livres por 12 min (18/11 18:30); 0,3 GB livres por 12 min (19/11 18:30) _(📏 medido)_
- Limite: disponível < 10% da RAM E < 2 GB (o cache reaproveitável conta como disponível) _(🧪 heurística)_
- Leitura de páginas do disco nesses momentos: 450/s (normal deste PC: 8/s) _(📏 medido)_
- Critério complementar: ≥ 3× o normal deste PC e ≥ 50/s _(🧪 heurística)_

Outra explicação possível: Um programa pesado usado só nesses momentos (não o uso normal); antivírus e indexação também leem páginas do disco.

O que sugerimos: Veja na aba Memória RAM quem mais usa memória. Se for o seu uso normal, mais RAM ajudaria.

Risco: Nenhum: nada é alterado.

O que não sabemos: Não sabemos ainda quanto isso afeta jogos (Etapa 5).

---

**[PROBLEMA · Problema confirmado] Memória comprometida perto do limite, de forma recorrente**

O Windows chegou perto do limite de memória que pode reservar para os programas, várias vezes. Perto de 100%, programas podem falhar ao pedir memória.

O que vimos:
- Memória comprometida ≥ 90%: até 93% por 12 min (17/11 18:30); até 93% por 12 min (18/11 18:30); até 93% por 12 min (19/11 18:30) _(📏 medido)_
- Limites: ≥ 5 min seguidos, em ≥ 3 sessões e ≥ 2 dias _(🧪 heurística)_
- O limite usado é o do momento: com paginação automática ele cresce (até 3× a RAM ou 4 GB, limitado a 1/8 do disco) _(📘 documentado)_

Outra explicação possível: Programas que reservam muita memória sem usar (ex.: máquinas virtuais) também elevam esse número.

O que sugerimos: Veja na aba Memória RAM quem mais usa memória nesses horários. Se for o seu uso normal, mais RAM ou um arquivo de paginação maior evitaria falhas.

Risco: Nenhum: nada é alterado.

O que não sabemos: Ainda não guardamos quais programas estavam abertos nesses momentos (fase 2).

---

Saúde do armazenamento: WDC PC SN530 — Saudável (informado pelo Windows)

## 4. Alerta do próprio disco × indício por contadores

> 2 recomendação(ões).

**[PROBLEMA · Problema confirmado] O Windows informa que o disco KINGSTON SFYRS1000G pode falhar**

Faça backup dos arquivos importantes deste disco. Isso não quer dizer que ele vai falhar hoje, mas é o aviso mais importante que um disco pode dar.

O que vimos:
- o Windows classifica a saúde do disco como AVISO _(⚠ do dispositivo)_

O que sugerimos: Mantenha backup em dia; se piorar, planeje a troca do disco.

Risco: Nenhum: nada é alterado.

---

**[PROBLEMA · Hipótese] Indício nos contadores do disco CT1000BX500SSD1**

Os contadores do disco mostram desgaste ou erros. Mantenha o backup em dia e acompanhe.

O que vimos:
- contador de desgaste em 93% (o limite estimado é 100%) _(🔢 contadores)_

Outra explicação possível: Contadores podem refletir eventos antigos ou isolados; o próprio disco não emitiu alerta.

O que sugerimos: Mantenha backup em dia; se piorar, planeje a troca do disco.

Risco: Nenhum: nada é alterado.

---

Saúde do armazenamento: KINGSTON SFYRS1000G — Aviso (informado pelo Windows) (alerta do dispositivo/Windows); CT1000BX500SSD1 — Saudável (informado pelo Windows) (indício por contadores)

## 5. Memória abaixo da velocidade dos módulos (2 módulos)

> 1 recomendação(ões).

**[PROBLEMA · Hipótese] A memória pode estar abaixo da velocidade dos módulos**

Os módulos indicam 3200 MT/s e o sistema usa 2133 MT/s. Isso NÃO garante que o seu PC suporte 3200 MT/s.

O que vimos:
- Velocidade em uso: 2133 MT/s · velocidade dos módulos: 3200 MT/s (2 módulo(s)) _(📏 medido)_
- Referência = o módulo mais lento do conjunto (todos trabalham na velocidade dele) _(📘 documentado)_
- Abaixo de 97% da velocidade dos módulos _(🧪 heurística)_

Outra explicação possível: A velocidade anunciada pelo módulo (perfil XMP/EXPO) é certificada pelo fabricante da MEMÓRIA, não pelo do processador: pode estar acima do que o processador ou a placa suportam oficialmente; o perfil pode ter sido desligado de propósito, por estabilidade.

O que sugerimos: Se quiser investigar: confira no site do fabricante do processador e da placa a velocidade OFICIAL suportada com esta quantidade de módulos; só então avalie o perfil XMP/EXPO na BIOS e teste a estabilidade antes do uso normal. O app não altera a BIOS.

Risco: Médio: memória acima do suportado pode causar travamentos, erros e corrupção de dados.

O que não sabemos: Não temos a especificação oficial do seu processador/placa nem medição de ganho; o benefício depende do uso e não pode ser estimado aqui.

---

Saúde do armazenamento: KINGSTON SFYRS1000G — Saudável (informado pelo Windows); CT1000BX500SSD1 — Saudável (informado pelo Windows)

## 6. TRIM desligado + registros num idioma não reconhecido

> 1 recomendação(ões). 1 regra(s) com partes não avaliadas (veja o motivo de cada uma).

**[MANUTENÇÃO · Problema confirmado] TRIM desligado no Windows (NTFS)**

Sem TRIM, SSDs perdem desempenho com o tempo. Não muda nada 'na hora'.

O que vimos:
- Configuração do Windows: TRIM desabilitado para NTFS _(📘 documentado)_
- 2 SSD(s) neste PC _(📏 medido)_

O que sugerimos: Reativar o TRIM (é o padrão do Windows); será oferecido como ajuste reversível.

Risco: Baixo; reversível.

---

**[INFORMAÇÃO · Observação] Driver de NVIDIA GeForce RTX 5070: 2 mês(es)**

O que vimos:
- Versão 32.0.16.1692 de 03/09/2026 _(📏 medido)_

O que não sabemos: A idade sozinha não indica problema: drivers antigos e estáveis são uma escolha legítima. Não há recomendação automática de atualizar.

---

Não avaliado:
- R14: TRIM em C: desconhecido — não há registros do otimizador ou o idioma deste Windows não é reconhecido
- R14: TRIM em E: desconhecido — não há registros do otimizador ou o idioma deste Windows não é reconhecido

Saúde do armazenamento: KINGSTON SFYRS1000G — Saudável (informado pelo Windows); CT1000BX500SSD1 — Saudável (informado pelo Windows)

## 7. Desktop em economia de energia (preferência)

> Nenhum problema encontrado. 8 verificação(ões) sem achados.

**[PREFERÊNCIA · Observação] Modo de economia de energia ativo neste PC de mesa**

Se foi intencional, está tudo certo. Esse modo limita a atividade para economizar energia.

O que vimos:
- Ativo: plano "Economia de energia" _(📘 documentado)_
- Sem bateria detectada (PC de mesa) _(📏 medido)_

O que sugerimos: Se não foi intencional: plano Equilibrado (aba Otimização Segura) ou Configurações > Sistema > Energia > Modo de energia.

Risco: Baixo; reversível.

O que não sabemos: Não medimos se isso afeta o seu desempenho; nenhum ganho é prometido.

---

Saúde do armazenamento: KINGSTON SFYRS1000G — Saudável (informado pelo Windows); CT1000BX500SSD1 — Saudável (informado pelo Windows)

## 8. Recomendação ignorada que volta por mudança relevante

- Depois de ignorar (15,5 GB livres): Nenhum problema encontrado. 8 verificação(ões) sem achados. Ignoradas: ['Pouco espaço livre na unidade do sistema (C:)']
- Espaço caiu para 7 GB: volta UMA vez — "o espaço livre caiu de 16,0 GB para 7,0 GB"

**[PROBLEMA · Problema confirmado] Pouco espaço livre na unidade do sistema (C:)**

Restam 7,0 GB em C:.

O que vimos:
- 7,0 GB livres em C: (1% de 500 GB) _(📏 medido)_
- Limites: manutenção < 20 GB, problema < 10 GB (a porcentagem não dispara o aviso; o aviso só sai 5 GB acima do limite) _(🧪 heurística)_
- Com pouco espaço: a paginação automática não consegue crescer (até 3× a RAM, limitada a 1/8 do disco) e atualizações do Windows podem falhar _(📘 documentado)_
- Abaixo de 10 GB desde 21/11 00:46 _(📏 medido)_

O que sugerimos: Na aba Limpeza, veja quanto cada categoria liberaria (a limpeza não tem desfazer). Mover arquivos grandes para outro disco também resolve.

Risco: Nenhum: nada é alterado automaticamente.
