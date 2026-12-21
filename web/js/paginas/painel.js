/* Painel: foguete + botão "Otimizar agora", indicadores, Antes × Depois e atividade recente.
   Mesmo fluxo e mesmos dados do Painel clássico (tudo vem de core/ pela ponte). */
(function () {
  const h = UI.h;
  const REFAZER_RESUMO_MS = 60000, MEMORIA_MS = 3000;

  App.pagina("painel", {
    titulo: () => App.info.saudacao,
    subtitulo: "Um clique em Otimizar agora faz tudo o que você configurou.",

    montar(el, pg) {
      const s = (pg.s = { rodando: false, resultado: false, resumo: null, resumoEm: 0, cmp: null, timer: 0 });

      /* ---------------------------------------------------------------- hero */
      const txt = h("div.hero-txt"), palcoBox = h("div.hero-palco");
      const hero = h("div.card.hero.surge", txt, palcoBox);
      el.append(hero);
      s.foguete = Foguete.criar(palcoBox);

      s.btn = h("button.btn.primario.grande", { onclick: () => otimizar(pg) }, UI.ico("foguete"), h("span.rot", "Otimizar agora"));
      s.lnkCfg = h("button.link", { onclick: () => configurar(pg) }, UI.ico("engrenagem"), h("span", "Configurar o botão"));
      s.lnkDet = h("button.link", { onclick: () => detalhes(pg), hidden: true }, UI.ico("lista"), h("span", "Ver o que foi feito"));
      s.estado = h("h2.hero-estado", "…");
      s.sub = h("p.hero-sub", "");
      s.vRepouso = h("div", { style: { display: "contents" } },
        h("div.rotulo", h("span.luz.ok"), "Otimização com um clique"), s.estado, s.sub,
        h("div.hero-acoes", s.btn), h("div.hero-links", s.lnkCfg, s.lnkDet));

      s.pct = h("div.hero-pct.num", "0", h("small", "%"));
      s.etapas = h("div.etapas");
      s.barra = UI.barra("hero-barra");
      s.passo = h("div.hero-passo", "Começando…");
      s.vRodando = h("div", { style: { display: "contents" }, hidden: true },
        h("div.rotulo", h("span.giro"), "Otimizando o seu PC"), s.pct, s.etapas, s.barra, s.passo);
      txt.append(s.vRepouso, s.vRodando);

      /* ---------------------------------------------------------------- indicadores */
      const grade = h("div.indicadores");
      el.append(grade);
      s.ind = {};
      const IND = [
        ["limpeza", "Espaço para liberar", "vassoura", "ciano", "limpeza", "barra"],
        ["memoria", "Memória em uso", "memoria", "azul", "ram", "medidor"],
        ["programas", "Programas abertos", "programas", "", () => configurar(pg), null],
        ["inicio", "Abrem com o Windows", "inicio", "azul", "segura", "barra"],
        ["ajustes", "Ajustes seguros aplicados", "escudo", "ok", "segura", "medidor"],
        ["saude", "Saúde do sistema", "saude", "", "recomendacoes", null],
      ];
      IND.forEach(([k, tit, ico, cor, destino, vis], i) => {
        const valor = h("div.valor.num", "—"), sub = h("div.sub", "lendo…");
        const extra = vis === "medidor" ? UI.medidor(72, 7) : null;
        const barra = vis === "barra" ? UI.barra() : null;
        const card = h("div.card.clicavel.ind.surge", { style: { "--i": i + 2 },
          onclick: () => (typeof destino === "function" ? destino() : App.ir(destino)) },
          h("div.ind-topo", h("div.chip-ico" + (cor ? "." + cor : ""), { html: Icone(ico) }), h("span.t", tit), h("span.seta", { html: Icone("seta") })),
          h("div.ind-meio", h("div", valor), extra),
          barra, sub);
        grade.append(card);
        s.ind[k] = { card, valor, sub, medidor: extra, barra };
      });
      s.luzSaude = h("span.luz");
      const caixaLuz = h("div.estado-luz", s.luzSaude);
      s.ind.saude.valor.before(caixaLuz);
      caixaLuz.append(s.ind.saude.valor);

      /* ---------------------------------------------------------------- linha de baixo */
      s.blocoCmp = h("div.card.bloco.surge", { style: { "--i": 8 } });
      s.blocoAtiv = h("div.card.bloco.surge", { style: { "--i": 9 } });
      el.append(h("div.linha2", s.blocoCmp, s.blocoAtiv));
      desenharCmp(pg);

      /* ---------------------------------------------------------------- eventos da tarefa */
      App.on("otimizar_progresso", (e) => progresso(pg, e));
      App.on("otimizar_fim", (e) => terminou(pg, e));
      App.on("diagnostico", () => { if (s.resumo) lerResumo(pg, true); });
      carregarRotina(pg);
      lerResumo(pg, true);
    },

    mostrar(pg) {
      const s = pg.s;
      if (s.resultado && !s.rodando) repouso(pg);
      lerResumo(pg);
      lerMemoria(pg);
      clearInterval(s.timer);
      s.timer = setInterval(() => lerMemoria(pg), MEMORIA_MS);
    },
    ocultar(pg) { clearInterval(pg.s.timer); },
  });

  /* ====================================================================== estados do hero */
  async function carregarRotina(pg) {
    const r = await App.api.rotina_carregar();
    pg.s.rotina = r;
    if (!pg.s.rodando && !pg.s.resultado) repouso(pg);
  }

  function repouso(pg) {
    const s = pg.s;
    s.resultado = false;
    s.foguete.repouso();
    s.vRodando.hidden = true; s.vRepouso.hidden = false;
    const aj = s.resumo && s.resumo.ajustes, lim = s.resumo && s.resumo.limpeza;
    const otimizado = aj && aj.pendentes === 0 && lim && !lim.bytes;
    s.estado.className = "hero-estado";
    s.estado.textContent = otimizado ? "PC otimizado" : "Pronto para decolar";
    const r = s.rotina;
    s.sub.textContent = r && r.cfg.configurado ? r.resumo : "Configure uma vez o que o botão faz — depois é só um clique.";
    s.btn.querySelector(".rot").textContent = "Otimizar agora";
    s.btn.disabled = false;
  }

  async function otimizar(pg) {
    const s = pg.s;
    if (s.rodando) return;
    await Analise.esperar();          // 1ª vez neste PC: conhecer a máquina antes de mexer
    const r = await App.api.otimizar_agora();
    if (!r.iniciado) {
      if (r.motivo === "configurar") return configurar(pg, true);
      if (r.motivo === "admin") {
        const ok = await UI.perguntar("Administrador necessário",
          "Para fechar todos os programas e limpar tudo, o Otimizador precisa rodar como administrador.\n\n" +
          "Reabrir agora como administrador? O Windows vai pedir a sua permissão; depois clique em \"Otimizar agora\" de novo.",
          "Reabrir como administrador", "Cancelar");
        if (ok) {
          const res = await App.api.reabrir_como_admin();
          if (res !== "ok") UI.informar("Não reaberto", "O pedido de administrador foi recusado ou falhou; nada foi feito.");
        }
      }
      return;
    }
    s.rodando = true; s.comparar = r.comparar; s.fase = null;
    s.vRepouso.hidden = true; s.vRodando.hidden = false;
    s.pct.firstChild.textContent = "0"; s.pct.dataset.valor = 0;
    s.barra.definir(0);
    s.passo.textContent = "Começando…";
    desenharEtapas(pg, r.comparar ? "antes" : "otimizar");
    s.foguete.acelerar(0, r.comparar ? "antes" : "otimizar");
  }

  function desenharEtapas(pg, fase) {
    const s = pg.s;
    const lista = s.comparar ? [["antes", "Medir antes", "medir"], ["otimizar", "Otimizar", "otimizar"], ["depois", "Medir depois", "grafico"]]
      : [["otimizar", "Otimizar", "otimizar"]];
    const idx = lista.findIndex(([k]) => k === fase);
    s.etapas.replaceChildren(...lista.map(([k, rot, ico], i) =>
      h("div.etapa" + (i < idx ? ".feita" : i === idx ? ".atual" : ""), i < idx ? UI.ico("check") : i === idx ? h("span.giro") : UI.ico(ico), rot)));
    s.fase = fase;
  }

  function progresso(pg, e) {
    const s = pg.s;
    if (!s.rodando) return;
    if (e.fase !== s.fase) desenharEtapas(pg, e.fase);
    const pct = Math.round(e.pct);
    if (pct > Number(s.pct.dataset.valor || 0)) {
      // o número é o nó de texto antes do <small>%</small>
      s.pctAlvo ||= { dataset: s.pct.dataset, set textContent(v) { s.pct.firstChild.textContent = v; } };
      UI.contar(s.pctAlvo, pct, (v) => String(Math.round(v)), 500);
      s.barra.definir(pct);
    }
    s.passo.textContent = e.texto;
    s.foguete.acelerar(pct, e.fase);
  }

  async function terminou(pg, r) {
    const s = pg.s;
    s.rodando = false; s.resultado = true;
    s.vRodando.hidden = true; s.vRepouso.hidden = false;
    s.btn.disabled = true;
    if (r.erro) {
      s.foguete.falha();
      s.estado.className = "hero-estado erro"; s.estado.textContent = "Não deu certo";
      s.sub.textContent = "O resto foi interrompido.";
    } else {
      await s.foguete.sucesso();
      s.estado.className = "hero-estado " + (r.simular ? "sim" : "ok");
      s.estado.textContent = r.simular ? "Simulação concluída" : "Pronto! PC otimizado";
      let sub = r.partes.join("\n") || (r.simular ? "nada foi alterado" : "tudo já estava otimizado");
      const ram = r.cmp && r.cmp.linhas.find((l) => l.id === "ram_mb" && l.veredito === "melhor");
      if (ram) sub += `\n${ram.dif_abs} de RAM a menos`;
      if (r.requer_reinicio && !r.simular) sub += "\nAlguns ajustes valem depois de reiniciar.";
      s.sub.textContent = sub;
      if (!r.simular) UI.toast("Otimização concluída");
    }
    s.btn.disabled = false;
    s.btn.querySelector(".rot").textContent = "Otimizar de novo";
    s.lnkDet.hidden = false;
    const falhou = r.erro || r.falhas;
    s.lnkDet.classList.toggle("aviso", !!falhou);
    s.lnkDet.replaceChildren(UI.ico(falhou ? "alerta" : "lista"), h("span",
      r.erro ? "Ver o erro" : r.falhas ? `${r.falhas} etapa${r.falhas > 1 ? "s" : ""} não ${r.falhas > 1 ? "deram" : "deu"} certo — ver` : "Ver o que foi feito"));
    if (r.cmp) { s.cmp = r.cmp; desenharCmp(pg); }
    lerResumo(pg, true);
    lerMemoria(pg);
  }

  async function detalhes(pg) {
    const r = await App.api.otimizar_detalhes();
    const tudoOk = r.linhas.every(([ok]) => ok);
    UI.modal({ titulo: "O que foi feito", icone: tudoOk ? "check" : "alerta", largo: false,
      corpo: UI.linhasResultado(r.linhas), botoes: [{ texto: "Fechar", valor: true, cls: "primario" }] });
  }

  /* ====================================================================== indicadores */
  async function lerResumo(pg, forcar) {
    const s = pg.s;
    if (!forcar && Date.now() - s.resumoEm < REFAZER_RESUMO_MS) return;
    s.resumoEm = Date.now();
    const r = await App.api.painel_resumo();
    s.resumo = r;
    const I = s.ind;

    if (r.limpeza) {
      setValor(I.limpeza.valor, r.limpeza.txt);
      I.limpeza.sub.textContent = "temporários, miniaturas e Lixeira";
    } else falhou(I.limpeza);
    if (r.disco) {
      const usado = 100 * (1 - r.disco.livre / r.disco.total);
      I.limpeza.barra.definir(usado);
      I.limpeza.barra.className = usado > 85 ? "barra aviso" : "barra";
      I.limpeza.sub.textContent = `temporários, miniaturas e Lixeira · disco C: ${Math.round(usado)}% usado, ${r.disco.livre_txt} livres`;
    }
    if (r.programas) {
      UI.contar(I.programas.valor, r.programas.n);
      I.programas.sub.textContent = `${r.programas.com_janela} com janela · usam ${r.programas.ram_txt} de RAM · toque para escolher quais fechar`;
    } else falhou(I.programas);
    if (r.inicio) {
      UI.contar(I.inicio.valor, r.inicio.ativos);
      I.inicio.barra.definir(r.inicio.total ? 100 * r.inicio.ativos / r.inicio.total : 0);
      I.inicio.sub.textContent = `de ${r.inicio.total} programas na inicialização`;
    } else falhou(I.inicio);
    if (r.ajustes) {
      const a = r.ajustes;
      I.ajustes.valor.innerHTML = "";
      const n = h("span", "0");
      I.ajustes.valor.append(n, h("small", "/" + a.total));
      UI.contar(n, a.aplicados);
      I.ajustes.medidor.definir(a.total ? 100 * a.aplicados / a.total : 0);
      I.ajustes.medidor.centro.textContent = a.total ? Math.round(100 * a.aplicados / a.total) + "%" : "—";
      I.ajustes.sub.textContent = a.pendentes ? `${a.pendentes} ${a.pendentes === 1 ? "ajuste pendente" : "ajustes pendentes"}` : "todos os ajustes seguros aplicados";
    } else falhou(I.ajustes);
    const d = r.diagnostico || {};
    if (!d.pronto) {
      I.saude.valor.textContent = "Analisando…"; I.saude.valor.classList.add("texto"); s.luzSaude.className = "luz";
      I.saude.sub.textContent = "o diagnóstico roda em segundo plano";
    } else {
      I.saude.valor.textContent = d.n ? `${d.n} ${d.n === 1 ? "ponto" : "pontos"} de atenção` : "Tudo certo";
      I.saude.valor.classList.add("texto");
      s.luzSaude.className = "luz " + (d.n ? "aviso" : "ok");
      I.saude.sub.textContent = `${d.ok} ${d.ok === 1 ? "verificação" : "verificações"} sem problema` + (d.n ? " · toque para ver as recomendações" : "");
      App.contagemRecomendacoes(d.n);
    }
    if (!s.rodando && !s.resultado) repouso(pg);
    desenharAtividade(pg);
  }

  function setValor(el, txt) {          // "4,0 MB" → número animado + unidade
    const m = /^([\d.,]+)\s*(.*)$/.exec(txt || "");
    if (!m) { el.textContent = txt; return; }
    const num = parseFloat(m[1].replace(/\./g, "").replace(",", ".")), casas = (m[1].split(",")[1] || "").length;
    el.innerHTML = "";
    const n = h("span", "0");
    el.append(n, h("small", m[2]));
    UI.contar(n, num, (v) => v.toLocaleString("pt-BR", { minimumFractionDigits: casas, maximumFractionDigits: casas }));
  }

  function falhou(ind) { ind.valor.textContent = "—"; ind.sub.textContent = "não foi possível ler"; }

  async function lerMemoria(pg) {
    try {
      const m = await App.api.memoria();
      const I = pg.s.ind.memoria;
      if (!I.valor.querySelector("span")) { I.valor.innerHTML = ""; I.valor.append(h("span", "0"), h("small", "%")); }
      UI.contar(I.valor.querySelector("span"), Math.round(m.pct), undefined, 600);
      I.medidor.definir(m.pct);
      I.medidor.centro.innerHTML = Icone("memoria", 'width="22" height="22" style="color:#7FB2FF"');
      I.sub.textContent = `${m.usado_txt} de ${m.total_txt}`;
    } catch (e) { /* janela fechando */ }
  }

  /* ====================================================================== Antes × Depois e atividade */
  function desenharCmp(pg) {
    const s = pg.s, b = s.blocoCmp, c = s.cmp;
    b.replaceChildren();
    b.append(h("div.bloco-cab", h("div.chip-ico", { html: Icone("grafico") }), h("h3", "Antes × Depois"),
      c ? h("small", `agora há pouco, ${c.hora}`) : null));
    if (!c) {
      b.append(h("div.vazio-cmp", h("span", "Depois de \"Otimizar agora\" com a comparação ligada, os ganhos medidos aparecem aqui: memória, processador e espaço liberado.")));
      return;
    }
    const ganhou = c.linhas.some((l) => l.veredito === "melhor");
    b.append(h("div.cmp-resumo" + (ganhou ? ".ok" : ""), (ganhou ? "✔ " : "") + c.resumo.charAt(0).toUpperCase() + c.resumo.slice(1)));
    const rot = { melhor: "melhorou", pior: "piorou", igual: "sem diferença", indisponivel: "indisponível" };
    b.append(h("div.cmp-grade", c.linhas.filter((l) => l.veredito !== "indisponivel").map((l, i) =>
      h("div.cmp-item.surge." + l.veredito, { style: { "--i": i } },
        h("div.n", l.nome),
        h("div.v.num", l.antes != null ? [h("span.de", l.antes + "  → "), " " + l.depois] : l.depois),
        h("div.d", l.veredito === "melhor" ? UI.ico("check") : l.veredito === "pior" ? UI.ico("alerta") : null,
          (l.dif ? l.dif + "  " : "") + rot[l.veredito])))));
    for (const a of c.avisos) b.append(h("div.cmp-aviso", "⚠ " + a));
    b.append(h("div.cmp-nota", `Medido por ${c.duracao_s} s antes e ${c.duracao_s} s depois. Só conta como diferença o que passa da variação normal da medição; ajustes que pedem reinício só aparecem depois de reiniciar.`));
  }

  function desenharAtividade(pg) {
    const s = pg.s, r = s.resumo || {}, b = s.blocoAtiv;
    const itens = [];
    const d = r.diagnostico || {};
    if (d.pronto) itens.push(["recomendacoes", d.n ? "aviso" : "ok", "Diagnóstico concluído", d.n ? `${d.n} recomendação(ões) para ver` : "Nada pedindo atenção agora", d.n ? ["Atenção", "aviso"] : ["OK", "ok"]]);
    else itens.push(["recomendacoes", "", "Diagnóstico", "Analisando o PC em segundo plano…", ["…", "neutro"]]);
    if (r.medir_pendente) itens.push(["medir", "ciano", "Medir o depois", "Reinicie e meça para ver os ganhos", ["Pendente", "info"]]);
    if (r.disco) {
      const pouco = r.disco.livre < r.disco.total * 0.15;
      itens.push(["disco", pouco ? "aviso" : "azul", pouco ? "C: com pouco espaço" : "Espaço no C:", `${r.disco.livre_txt} livres de ${r.disco.total_txt}`, pouco ? ["Aviso", "aviso"] : ["OK", "ok"]]);
    }
    if (r.ultima) itens.push(["historico", "", "Última alteração", `${r.ultima.origem} · ${r.ultima.itens} item(ns)`, [r.ultima.quando, "neutro"]]);
    else itens.push(["historico", "", "Nenhuma alteração ainda", "Tudo o que o app fizer fica no Histórico", ["Dica", "info"]]);
    b.replaceChildren(h("div.bloco-cab", h("div.chip-ico.azul", { html: Icone("relogio") }), h("h3", "Atividade recente")),
      h("div.ativ", itens.slice(0, 4).map(([ico, cor, tit, sub, [tag, tipo]]) =>
        h("div.ativ-item", h("div.chip-ico" + (cor ? "." + cor : ""), { html: Icone(ico) }), h("div", h("b", tit), h("small", sub)), UI.selo(tag, tipo)))));
  }

  /* ====================================================================== configurar o botão */
  async function configurar(pg, rodarDepois) {
    const s = pg.s;
    if (s.rodando) return;
    const corpo = h("div", UI.carregando("Lendo os programas abertos e instalados…"));
    const fecharModal = { fn: null };
    const promessa = UI.modal({ titulo: "O que o botão faz", icone: "engrenagem", largo: true,
      sub: "Escolha uma vez. Depois, um clique em \"Otimizar agora\" faz tudo sozinho.",
      corpo, botoes: [
        { texto: "Cancelar", cls: "fantasma esq", valor: null },
        { texto: "Só salvar", acao: (fim) => salvar(fim, false) },
        { texto: "Salvar e otimizar agora", cls: "primario", icone: "foguete", acao: (fim) => salvar(fim, true) },
      ] });
    const [rot, listas] = await Promise.all([App.api.rotina_carregar(), App.api.rotina_listas()]);
    const cfg = rot.cfg;
    const escolhidos = new Map(cfg.fechar.map((x) => [x.nome, x]));
    const progs = new Map();       // nome -> {rotulo, marcado, forcar, linha, busca}

    const lista = h("div");
    const busca = h("input", { placeholder: "Procurar programa…" });
    const todos = UI.marcar("Selecionar todos", false, (v) => visiveis().forEach((p) => marcarProg(p, v, v ? undefined : false)));
    const finTodos = UI.marcar("Finalizar tarefa em todos", false, (v) => { visiveis().forEach((p) => marcarProg(p, v ? true : undefined, v)); if (v) todos.input.checked = true; }, "perigo");
    const linha = (nome, rotulo, info, sugerido, marcado) => {
      if (progs.has(nome)) return;
      const esc = escolhidos.get(nome) || {};
      const p = { nome, rotulo, marcado: marcado ?? escolhidos.has(nome), forcar: !!esc.forcar, busca: (rotulo + " " + nome).toLowerCase() };
      p.chk = UI.marcar(rotulo, p.marcado, (v) => marcarProg(p, v, v ? undefined : false));
      p.fin = UI.marcar("Finalizar tarefa", p.forcar, (v) => marcarProg(p, v ? true : undefined, v), "perigo");
      p.fin.classList.add("fin");
      p.linha = h("div.prog" + (p.marcado ? ".marcado" : ""), p.chk, h("span.info", info), sugerido ? UI.selo("comum fechar antes de jogar", "info") : null, p.fin);
      progs.set(nome, p);
      return p.linha;
    };
    function marcarProg(p, marcado, forcar) {
      if (marcado !== undefined) { p.marcado = marcado; p.chk.input.checked = marcado; }
      if (forcar !== undefined) { p.forcar = forcar; p.fin.input.checked = forcar; if (forcar) { p.marcado = true; p.chk.input.checked = true; } }
      p.linha.classList.toggle("marcado", p.marcado);
    }
    const visiveis = () => [...progs.values()].filter((p) => !p.linha.hidden);
    busca.addEventListener("input", () => {
      const q = busca.value.trim().toLowerCase();
      for (const p of progs.values()) p.linha.hidden = !!q && !p.busca.includes(q);
      for (const g of lista.querySelectorAll(".grupo-prog")) g.hidden = ![...g.querySelectorAll(".prog")].some((x) => !x.hidden);
    });

    const abertosNomes = new Set(listas.abertos.map((a) => a.nome));
    const instNomes = new Set(listas.instalados.map((a) => a.nome));
    const extras = cfg.fechar.filter((x) => !abertosNomes.has(x.nome) && !instNomes.has(x.nome));
    const gA = h("div.grupo-prog", h("div.cfg-grupo-tit", `Abertos agora (${listas.abertos.length})`),
      listas.abertos.length ? listas.abertos.map((a) => linha(a.nome, a.rotulo, `${a.ram_txt} de RAM · ${a.janela ? "com janela" : "em segundo plano"}`, a.sugerido))
        : h("p.cfg-nota", "Nenhum programa seu aberto agora."));
    const gI = h("div.grupo-prog", h("div.cfg-grupo-tit", `Instalados — fecha quando estiverem abertos (${listas.instalados.length + extras.length})`),
      extras.map((x) => linha(x.nome, x.rotulo, "adicionado por você", false)),
      listas.instalados.map((a) => linha(a.nome, a.rotulo, "não está aberto agora", a.sugerido)));
    lista.append(gA, gI);

    const adicionar = h("button.btn", { onclick: async () => {
      const r = await App.api.rotina_escolher_exe();
      if (r.protegido) return UI.informar("Programa protegido", "Esse programa é do Windows, de um driver ou do próprio Otimizador e não pode ser fechado pelo botão.");
      if (!r.ok) return;
      if (progs.has(r.nome)) marcarProg(progs.get(r.nome), true);
      else gI.insertBefore(linha(r.nome, r.rotulo, "adicionado por você", false, true), gI.children[1] || null);
      busca.value = ""; busca.dispatchEvent(new Event("input"));
    } }, UI.ico("mais"), "Adicionar outro programa…");

    const limpar = new Map();
    const limpEls = listas.limpeza.map((a) => {
      const m = UI.marcar(a.nome, cfg.limpar.includes(a.id));
      limpar.set(a.id, m.input);
      return h("div.limp", m, a.aviso ? h("small", "⚠ " + a.aviso) : a.requer_admin ? h("small.neutro", "precisa de administrador") : null);
    });
    const comparar = UI.marcar(`Comparar o antes e o depois (mede ${listas.duracao_s} s antes e ${listas.duracao_s} s depois e mostra no Painel)`, cfg.comparar);
    const dns = UI.marcar("Limpar o cache de DNS", cfg.dns);
    const ajustes = UI.marcar("Aplicar os ajustes da Otimização Segura que faltarem (com ponto de restauração; desfazíveis pelo Histórico)", cfg.ajustes);

    corpo.replaceChildren(
      h("div.cfg-sec", h("span.n", "1"), "Fechar estes programas"),
      h("p.cfg-nota", "Normal: o programa recebe o pedido de fechar (como clicar no X); se tiver algo sem salvar, ele pergunta e fica aberto. O que só se esconde perto do relógio é fechado mesmo assim. \"Finalizar tarefa\": encerra na hora, como no Gerenciador de Tarefas — o que não foi salvo se perde. Programas do Windows, drivers, o antivírus, anti-cheats e o Xbox não aparecem aqui. Cuidado: fechar Claude, Codex ou node encerra esses assistentes no meio do que estiverem fazendo."),
      h("div.cfg-busca", h("label.campo", UI.ico("busca"), busca), adicionar),
      h("div.cfg-todos", todos, finTodos),
      lista,
      h("div.cfg-sec", h("span.n", "2"), "Limpar"), ...limpEls,
      h("div.cfg-sec", h("span.n", "3"), "Também"), h("div.opcoes", comparar, dns, ajustes));

    async function salvar(fim, rodar) {
      const nova = {
        fechar: [...progs.values()].filter((p) => p.marcado).map((p) => ({ nome: p.nome, rotulo: p.rotulo, forcar: p.forcar })),
        limpar: [...limpar].filter(([, inp]) => inp.checked).map(([id]) => id),
        comparar: comparar.input.checked, dns: dns.input.checked, ajustes: ajustes.input.checked,
      };
      pg.s.rotina = await App.api.rotina_salvar(nova);
      fim(true);
      if (!pg.s.resultado) repouso(pg);
      UI.toast("Configuração salva");
      if (rodar) otimizar(pg);
    }
    void promessa; void rodarDepois; void fecharModal;
  }
})();
