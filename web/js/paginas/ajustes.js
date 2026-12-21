/* Ajustes (Segura e Agressiva). Mesmo comportamento da clássica: mexer no interruptor só marca PENDENTE;
   "Aplicar alterações (N)" confirma e aplica tudo junto (ponto de restauração + backup + histórico). */
(function () {
  const h = UI.h;
  const ICONE_GRUPO = { "Energia e desempenho": "otimizar", "Privacidade e anúncios": "escudo", "Visual": "painel",
    "Mouse": "ajustes", "Conforto": "saude", "Serviços sem uso": "engrenagem", "Máquina de trabalho (caixa)": "escudo" };
  // Veredito do Hardware Analyzer para ESTE PC: [texto do selo, cor]
  const SELO_HA = { compativel: null, compativel_com_ressalvas: ["Com ressalvas neste PC", "aviso"],
    desnecessaria: ["Sem efeito neste PC", "neutro"], indeterminada: ["Analisador: indeterminado", "neutro"],
    incompativel: ["Bloqueado: incompatível", "perigo"], potencialmente_prejudicial: ["Bloqueado: prejudicial aqui", "perigo"] };

  function pagina(aba, titulo, subtitulo) {
    App.pagina(aba, {
      titulo, subtitulo,
      montar(el, pg) {
        const s = (pg.s = { pend: new Map(), estados: {}, cards: new Map(), carregando: false, ocupado: false, lista: null });
        s.btnAplicar = h("button.btn.primario", { onclick: () => aplicar(pg), disabled: true }, UI.ico("check"), h("span.rot", "Aplicar alterações (0)"));
        s.btnDesc = h("button.btn", { onclick: () => descartar(pg), disabled: true }, "Descartar");
        s.btnAtual = h("button.btn", { onclick: () => recarregar(pg), title: "Ler de novo o estado real" }, UI.ico("reiniciar"));
        pg.acoes.append(s.btnAtual, s.btnDesc, s.btnAplicar);

        s.resumo = h("div.aj-resumo.card.surge");
        el.append(s.resumo);
        s.corpo = h("div", UI.carregando("Lendo os ajustes…"));
        el.append(s.corpo);
        s.barraPend = h("div.barra-pend", h("span.luz.aviso"), h("b.rot", ""), h("span.det", ""),
          h("button.btn.fantasma", { onclick: () => descartar(pg) }, "Descartar"),
          h("button.btn.primario", { onclick: () => aplicar(pg) }, UI.ico("check"), "Aplicar agora"));
        el.append(s.barraPend);
        montarLista(pg);
      },
      mostrar(pg) { if (pg.s.lista) recarregar(pg); },
    });
  }

  async function montarLista(pg) {
    const s = pg.s;
    const L = (s.lista = await App.api.ajustes_listar(pg.alvo));
    const corpo = h("div");
    if (L.aviso) corpo.append(h("div.aviso-caixa.perigo.surge", { style: { marginBottom: "6px" } }, UI.ico("alerta"), h("span", L.aviso)));
    const A = L.analisador;
    if (A && A.disponivel) corpo.append(h("div.aviso-caixa.info.surge", { style: { marginBottom: "6px" } }, UI.ico("escudo"),
      h("span", `Hardware Analyzer: ${A.aparelho} · desempenho ${String(A.classe).toLowerCase()}` +
        (A.modo_pdv ? " · MÁQUINA DE CAIXA: proteções ativas" : "") +
        ". Cada ajuste mostra se faz sentido neste PC; os bloqueados não podem ser aplicados." +
        (A.gargalos && A.gargalos.length ? ` Gargalo principal: ${A.gargalos[0]}.` : ""))));
    else if (A && A.encontrado) corpo.append(h("div.aviso-caixa.info.surge", { style: { marginBottom: "6px" } }, UI.ico("info"),
      h("span", A.rodando ? "Hardware Analyzer analisando este PC… reabra a aba em alguns segundos." :
        "Hardware Analyzer encontrado, mas ainda sem análise deste PC.")));
    let i = 0;
    for (const g of L.grupos) {
      corpo.append(h("div.secao-tit.aj-sec", UI.ico(ICONE_GRUPO[g.nome] || "ajustes"), g.nome, h("span.qtd", String(g.itens.length))));
      corpo.append(h("div.aj-grade", g.itens.map((t) => cardAjuste(pg, t, i++))));
    }
    s.secDin = h("div");
    corpo.append(h("div.secao-tit.aj-sec", UI.ico(L.din.din_tipo === "inicio" ? "inicio" : "programas"), L.din.din_titulo),
      h("p.aj-din-txt", L.din.din_texto), s.secDin);
    s.corpo.replaceWith(corpo);
    s.corpo = corpo;
    recarregar(pg);
  }

  /* ------------------------------------------------------------------ card de um ajuste */
  function cardAjuste(pg, t, i) {
    const s = pg.s;
    const [rt, rc] = Lote.RISCO[t.risco] || Lote.RISCO.baixo;
    const sw = UI.interruptor(false, (v) => mudou(pg, t, v), true);
    const estado = h("span.aj-estado", h("span.luz"), h("span.txt", "lendo…"));
    const det = h("div.aj-det");
    const ha = t.analisador;
    const seloHA = ha ? (ha.recomendada ? ["★ Recomendado para este PC", "ok"] : SELO_HA[ha.status]) : null;
    const linhaHA = ha && ha.status !== "compativel" ?
      h("p.aj-ha." + (ha.politica === "bloquear" ? "perigo" : "aviso"), "Hardware Analyzer: " + ha.justificativa) : null;
    let aberto = false;
    const lnk = h("button.link", { onclick: () => {
      aberto = !aberto;
      if (aberto && !det.childElementCount) preencherDetalhes(pg, t, det);
      card.classList.toggle("aberto", aberto);
      lnk.lastChild.textContent = aberto ? "Ocultar detalhes" : "Ver detalhes";
    } }, UI.ico("seta_baixo"), h("span", "Ver detalhes"));
    const card = h("div.card.aj-card.surge.risco-" + t.risco, { style: { "--i": Math.min(i, 14) } },
      h("div.aj-topo", h("div.aj-nome", h("b", t.nome),
        h("div.aj-selos", UI.selo(rt, rc), t.requer_reinicio ? UI.selo("Requer reinício", "info") : null,
          seloHA ? UI.selo(seloHA[0], seloHA[1]) : null, h("span.selo-pend"))), sw),
      h("p.aj-desc", t.descricao), linhaHA,
      h("div.aj-pe", estado, lnk), det);
    s.cards.set(t.id, { card, sw, estado, t, det });
    return card;
  }

  function preencherDetalhes(pg, t, det) {
    const e = pg.s.estados[t.id];
    det.append(...[["check", "Ganho", t.ganho, "ok"], ["alerta", "Efeito colateral", t.efeito, "aviso"],
      ["reiniciar", "Como desfazer", t.desfazer, "info"], ["info", "Estado lido", e ? e.detalhe : "lendo…", "neutro"]]
      .map(([ico, tit, txt, cor]) => h("div.aj-det-l." + cor, UI.ico(ico), h("div", h("b", tit), h("span" + (tit === "Estado lido" ? ".lido" : ""), txt)))));
  }

  /* ------------------------------------------------------------------ linhas dinâmicas */
  function linhaInicio(pg, it) {
    const t = { id: it.id, nome: it.nome, inverso: true };
    const sw = UI.interruptor(false, (v) => mudou(pg, t, !v), true);       // ligado = inicia com o Windows
    const estado = h("span.aj-estado", h("span.luz"), h("span.txt", ""));
    const card = h("div.card.aj-linha",
      h("div.chip-ico.azul", { html: Icone("inicio") }),
      h("div.aj-linha-txt", h("div", h("b", it.nome), " ", UI.selo(it.origem, "neutro"), h("span.selo-pend")),
        it.nota ? h("small." + (it.nota[0] === "aviso" ? "aviso" : "info"), (it.nota[0] === "aviso" ? "⚠ " : "ℹ ") + it.nota[1]) : null, estado),
      h("span.aj-sw-rot", "Inicia com o Windows"), sw);
    pg.s.cards.set(it.id, { card, sw, estado, t, inverso: true });
    return card;
  }

  /* ------------------------------------------------------------------ estados */
  async function recarregar(pg) {
    const s = pg.s;
    if (s.carregando || s.ocupado || !s.lista) return;
    s.carregando = true; botoes(pg);
    s.btnAtual.classList.add("girando");
    const r = await App.api.ajustes_estados(pg.alvo);
    s.carregando = false;
    s.btnAtual.classList.remove("girando");
    s.estados = r.estados;
    // seção dinâmica
    const ids = new Set(r.din.map((x) => x.id));
    s.fixos ||= new Set(s.lista.grupos.flatMap((g) => g.itens.map((x) => x.id)));
    for (const [id, c] of [...s.cards]) if (!s.fixos.has(id) && !ids.has(id)) { c.card.remove(); s.cards.delete(id); s.pend.delete(id); }
    if (!r.din.length) s.secDin.replaceChildren(h("p.aj-din-txt" + (r.erro_din ? ".aviso" : ""), r.erro_din ? "Erro ao ler a lista: " + r.erro_din : s.lista.din.din_vazio));
    else {
      if (!s.secDin.querySelector(".aj-grade, .aj-lista")) s.secDin.replaceChildren(h(s.lista.din.din_tipo === "inicio" ? "div.aj-lista" : "div.aj-grade"));
      const cont = s.secDin.firstChild;
      r.din.forEach((it, i) => { if (!s.cards.has(it.id)) cont.append(s.lista.din.din_tipo === "inicio" ? linhaInicio(pg, it) : cardAjuste(pg, it, i)); });
    }
    for (const [id, e] of Object.entries(r.estados)) {
      const c = s.cards.get(id);
      if (!c) continue;
      if (s.pend.has(id) && !!e.aplicado === s.pend.get(id).aplicar) s.pend.delete(id);
      mostrarEstado(pg, c, e);
    }
    resumo(pg);
    botoes(pg);
  }

  function mostrarEstado(pg, c, e) {
    const inp = c.sw.input, pend = pg.s.pend.get(c.t.id);
    // bloqueado pelo Hardware Analyzer: não deixa APLICAR; se já estava aplicado, desfazer continua livre
    const bloq = c.t.analisador && c.t.analisador.politica === "bloquear" && !e.aplicado;
    inp.disabled = !e.disponivel || bloq;
    const aplicado = pend ? pend.aplicar : !!e.aplicado;
    inp.checked = e.disponivel && (c.inverso ? !aplicado : aplicado);
    const luz = c.estado.querySelector(".luz"), txt = c.estado.querySelector(".txt");
    if (!e.disponivel) { luz.className = "luz"; txt.textContent = "Não disponível neste PC"; }
    else if (c.inverso) { luz.className = "luz " + (e.aplicado ? "" : "ok"); txt.textContent = e.aplicado ? "Desativado na inicialização" : "Ativo na inicialização"; }
    else if (e.aplicado == null) { luz.className = "luz aviso"; txt.textContent = "Estado indeterminado"; }
    else { luz.className = "luz " + (e.aplicado ? "ok" : ""); txt.textContent = e.aplicado ? "Aplicado" : "Não aplicado"; }
    const lido = c.det && c.det.querySelector(".lido");
    if (lido) lido.textContent = e.detalhe;
    marcarPendente(c, !!pend);
  }

  function marcarPendente(c, pend) {
    c.card.classList.toggle("pendente", pend);
    const sp = c.card.querySelector(".selo-pend");
    sp.replaceChildren(pend ? UI.selo("● Pendente", "aviso") : "");
  }

  function mudou(pg, t, aplicar) {
    const s = pg.s, e = s.estados[t.id];
    if (!e || !e.disponivel) return;
    if (aplicar && t.analisador && t.analisador.politica === "bloquear" && !e.aplicado) return;
    if (aplicar === !!e.aplicado) s.pend.delete(t.id); else s.pend.set(t.id, { id: t.id, aplicar });
    marcarPendente(s.cards.get(t.id), s.pend.has(t.id));
    botoes(pg);
  }

  function descartar(pg) {
    const s = pg.s;
    const ids = [...s.pend.keys()];
    s.pend.clear();
    for (const id of ids) { const c = s.cards.get(id); if (c) mostrarEstado(pg, c, s.estados[id]); }
    botoes(pg);
  }

  function botoes(pg) {
    const s = pg.s, n = s.pend.size;
    const pode = n && !s.ocupado && !s.carregando && [...s.pend.keys()].every((id) => id in s.estados);
    s.btnAplicar.querySelector(".rot").textContent = s.carregando && n ? `Lendo o estado atual… (${n})` : `Aplicar alterações (${n})`;
    s.btnAplicar.disabled = !pode;
    s.btnDesc.disabled = !n || s.ocupado;
    const ap = [...s.pend.values()].filter((m) => m.aplicar).length;
    s.barraPend.classList.toggle("visivel", n > 0);
    s.barraPend.querySelector(".rot").textContent = `${n} ${n === 1 ? "alteração pendente" : "alterações pendentes"}`;
    s.barraPend.querySelector(".det").textContent = [ap ? `${ap} para aplicar` : "", n - ap ? `${n - ap} para desfazer` : ""].filter(Boolean).join(" · ");
    s.barraPend.querySelector(".btn.primario").disabled = !pode;
  }

  function resumo(pg) {
    const s = pg.s;
    const fixos = s.lista.grupos.flatMap((g) => g.itens.map((t) => s.estados[t.id])).filter((e) => e && e.disponivel);
    const ap = fixos.filter((e) => e.aplicado).length, tot = fixos.length;
    if (!s.med) {
      s.med = UI.medidor(78, 8);
      s.resNum = h("div.valor.num", "0");
      s.resTxt = h("div.sub");
      s.resumo.append(s.med, h("div.aj-res-txt", h("div.t", pg.alvo === "agressiva" ? "Ajustes agressivos aplicados" : "Ajustes seguros aplicados"), s.resNum, s.resTxt),
        h("div.aj-legenda", UI.selo("Risco baixo", "ok"), UI.selo("Risco médio", "aviso"), UI.selo("Risco alto", "perigo"),
          h("small", "Mexer no interruptor só marca como pendente — nada muda até você aplicar.")));
    }
    s.med.definir(tot ? 100 * ap / tot : 0);
    s.med.centro.textContent = tot ? Math.round(100 * ap / tot) + "%" : "—";
    s.resNum.innerHTML = "";
    const n = h("span", "0");
    s.resNum.append(n, h("small", ` de ${tot}`));
    UI.contar(n, ap);
    s.resTxt.textContent = tot - ap ? `${tot - ap} ainda não ${tot - ap === 1 ? "aplicado" : "aplicados"}` : "todos aplicados";
  }

  async function aplicar(pg) {
    const s = pg.s;
    if (!s.pend.size || s.ocupado || s.carregando) return;
    const ordem = [...s.cards.keys()];
    const mudancas = [...s.pend.values()].sort((a, b) => ordem.indexOf(a.id) - ordem.indexOf(b.id));
    s.ocupado = true; botoes(pg);
    const r = await Lote.executar(pg.alvo, mudancas, "Ajustes — " + (pg.alvo === "segura" ? "Segura" : "Agressiva"));
    s.ocupado = false;
    if (r && r.resultados) for (const x of r.resultados) s.pend.delete(x.id);
    botoes(pg);
    recarregar(pg);
  }

  pagina("segura", "Ajustes", "Baixo risco e ganho comprovado. Tudo pode ser desfeito.");
  pagina("agressiva", "Ajustes", "Mais leveza, mais risco. Leia os avisos de cada item antes de aplicar.");
})();
