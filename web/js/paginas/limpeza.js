/* Limpeza: Analisar (só mede) → marcar → confirmar → limpar. Sem desfazer (avisos mantidos). */
(function () {
  const h = UI.h;
  const ICONE = { temp_usuario: "limpeza", temp_windows: "engrenagem", update_download: "reiniciar", miniaturas: "painel",
    shader_nvidia: "jogos", shader_directx: "jogos", lixeira: "limpeza" };
  const fmtBytes = (b) => {
    const u = ["B", "KB", "MB", "GB", "TB"]; let i = 0, v = b;
    while (v >= 1024 && i < u.length - 1) { v /= 1024; i++; }
    return (i ? v.toLocaleString("pt-BR", { minimumFractionDigits: 1, maximumFractionDigits: 1 }) : Math.round(v)) + " " + u[i];
  };

  App.pagina("limpeza", {
    titulo: "Limpeza",
    subtitulo: "Libera espaço em disco. Atenção: limpeza NÃO tem desfazer.",
    async montar(el, pg) {
      const s = (pg.s = { med: {}, ocupado: false, analisando: false, dismAnalisando: false, cards: {} });
      s.btnAnalisar = h("button.btn", { onclick: () => analisar(pg) }, UI.ico("busca"), h("span.rot", "Analisar"));
      s.btnLimpar = h("button.btn.primario", { onclick: () => limpar(pg), disabled: true }, UI.ico("vassoura"), h("span.rot", "Limpar selecionados"));
      pg.acoes.append(s.btnAnalisar, s.btnLimpar);

      // disco
      s.donut = donut();
      s.total = h("div.lp-total.num", "0 B");
      s.legenda = h("div.lp-legenda");
      s.status = h("div.lp-status", "");
      el.append(h("div.card.lp-disco.surge", s.donut.el,
        h("div.lp-info", h("div.rotulo-sec", "Disco C:"), s.legenda,
          h("div.lp-sel", h("span", "Selecionado para liberar"), s.total), s.status)));
      el.append(h("div.aviso-caixa.surge", { style: { marginTop: "16px", "--i": 1 } }, UI.ico("alerta"),
        h("span", h("b", "Limpeza NÃO tem desfazer: "), "o que for apagado some de vez. \"Analisar\" só mede — nada é apagado até você confirmar.")));

      const info = await App.api.limpeza_info();
      s.info = info;
      const grade = h("div.lp-grade");
      info.alvos.forEach((a, i) => grade.append(card(pg, a, i)));
      el.append(h("div.secao-tit", "Categorias"), grade);

      // DISM
      s.dism = { chk: UI.marcar(null, false, () => botoes(pg)) };
      s.dism.res = h("div.lp-res", "");
      el.append(h("div.secao-tit", "Componentes do Windows"),
        h("div.card.lp-card.lp-dism.surge", h("div.lp-cab", h("div.chip-ico.aviso", { html: Icone("escudo") }),
          h("div.lp-nome", h("b", "Limpeza de componentes do Windows (DISM)"), UI.selo("Sem desfazer", "aviso")), s.dism.chk),
          h("p.lp-desc", "Roda DISM /StartComponentCleanup: apaga versões antigas de componentes que o Windows Update deixou guardadas na pasta WinSxS. Pode levar de 5 a 20 minutos."),
          h("p.lp-aviso", "⚠ Depois disso não dá mais para DESINSTALAR as atualizações do Windows que já estão instaladas. O Windows continua funcionando e atualizando normalmente."),
          s.dism.res));
      mostrarDisco(pg, info.disco);
      App.on("dism_analise", (r) => dismPronto(pg, r));
      analisar(pg, true);
    },
  });

  function card(pg, a, i) {
    const s = pg.s;
    const chk = UI.marcar(null, a.marcado, () => { c.card.classList.toggle("marcado", chk.input.checked); botoes(pg); });
    const tam = h("div.lp-tam.num", "—"), qtd = h("div.lp-qtd", ""), res = h("div.lp-res", "Clique em Analisar para medir.");
    const barra = UI.barra();
    const c = {
      chk, tam, qtd, res, barra, a,
      card: h("div.card.lp-card.surge" + (a.marcado ? ".marcado" : ""), { style: { "--i": Math.min(i + 2, 12) } },
        h("div.lp-cab", h("div.chip-ico.ciano", { html: Icone(ICONE[a.id] || "limpeza") }),
          h("div.lp-nome", h("b", a.nome), UI.selo("Sem desfazer", "aviso")), chk),
        h("p.lp-desc", a.descricao),
        a.aviso ? h("p.lp-aviso", "⚠ " + a.aviso) : null,
        h("div.lp-medida", tam, qtd), barra, res, h("div.lp-feito", { html: Icone("check") })),
    };
    s.cards[a.id] = c;
    return c.card;
  }

  /* ------------------------------------------------------------------ disco (gráfico circular) */
  function donut() {
    const T = 168, E = 16, r = (T - E) / 2, C = 2 * Math.PI * r;
    const el = h("div.lp-donut");
    el.innerHTML = `<svg width="${T}" height="${T}" viewBox="0 0 ${T} ${T}"><defs>
      <linearGradient id="lp-g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#4C8DFF"/><stop offset="1" stop-color="#A855F7"/></linearGradient></defs>
      <circle cx="${T / 2}" cy="${T / 2}" r="${r}" fill="none" stroke="rgba(140,160,255,.12)" stroke-width="${E}"/>
      <circle class="usado" cx="${T / 2}" cy="${T / 2}" r="${r}" fill="none" stroke="url(#lp-g)" stroke-width="${E}" stroke-dasharray="0 ${C}" stroke-linecap="round"/>
      <circle class="sel" cx="${T / 2}" cy="${T / 2}" r="${r}" fill="none" stroke="#38E1FF" stroke-width="${E}" stroke-dasharray="0 ${C}"/>
      </svg><div class="lp-varre"></div><div class="lp-centro"><b class="num">—</b><small>usado</small></div>`;
    const usado = el.querySelector(".usado"), sel = el.querySelector(".sel"), centro = el.querySelector(".lp-centro b");
    return {
      el,
      definir(pUsado, pSel) {
        requestAnimationFrame(() => {
          usado.style.strokeDasharray = `${C * pUsado} ${C}`;
          const s = Math.min(pSel, pUsado);
          sel.style.strokeDasharray = `${C * s} ${C}`;
          sel.style.strokeDashoffset = `${-C * (pUsado - s)}`;
        });
        UI.contar(centro, Math.round(pUsado * 100), (v) => Math.round(v) + "%");
      },
    };
  }

  function mostrarDisco(pg, d) {
    const s = pg.s;
    if (!d) return;
    s.disco = d;
    s.legenda.replaceChildren(
      h("span", h("i.cor.usado"), "Usado ", h("b", d.usado_txt)),
      h("span", h("i.cor.livre"), "Livre ", h("b", d.livre_txt)),
      h("span", h("i.cor.sel"), "Selecionado para limpar"),
      h("span.tot", "Capacidade ", h("b", d.total_txt)));
    atualizarSel(pg);
  }

  function atualizarSel(pg) {
    const s = pg.s, d = s.disco;
    const total = selecionados(pg).reduce((t, a) => t + s.med[a].bytes, 0);
    UI.contar(s.total, total, fmtBytes, 700);
    if (d) s.donut.definir(d.usado / d.total, total / d.total);
  }

  /* ------------------------------------------------------------------ analisar */
  async function analisar(pg, incluirDism = true) {
    const s = pg.s;
    if (s.ocupado || s.analisando) return;
    s.analisando = true; s.med = {};
    s.donut.el.classList.add("varrendo");
    s.btnAnalisar.classList.add("girando");
    s.btnAnalisar.querySelector(".rot").textContent = "Analisando…";
    s.status.textContent = "Medindo os arquivos… nada é apagado.";
    for (const c of Object.values(s.cards)) { c.tam.innerHTML = '<span class="esqueleto" style="display:inline-block;width:90px;height:22px"></span>'; c.qtd.textContent = ""; c.res.textContent = ""; c.card.classList.remove("feito"); }
    botoes(pg);
    if (incluirDism && !s.dismAnalisando) {
      if (s.info.admin) {
        const r = await App.api.limpeza_dism_analisar();
        if (r.iniciado) {
          s.dismAnalisando = true; s.dism.chk.input.checked = false;
          s.dism.res.textContent = "Analisando com o DISM (só leitura; leva 1 a 3 minutos)… Enquanto isso você já pode limpar os outros itens.";
          s.dism.res.className = "lp-res";
        }
      } else {
        s.dism.res.textContent = "A análise do DISM precisa do app aberto como administrador.";
        s.dism.res.className = "lp-res aviso";
      }
    }
    const r = await App.api.limpeza_medir();
    const maior = Math.max(1, ...Object.values(r.res).map((x) => x.bytes || 0));
    for (const [id, m] of Object.entries(r.res)) {
      const c = s.cards[id];
      if (!c) continue;
      c.res.className = "lp-res";
      if (m.erro) { c.tam.textContent = "—"; c.res.textContent = "Erro ao medir: " + m.erro; c.res.classList.add("erro"); c.barra.definir(0); continue; }
      s.med[id] = m;
      if (m.vazio || m.precisa_admin) { c.tam.textContent = "—"; c.res.textContent = m.msg; if (m.precisa_admin) c.res.classList.add("aviso"); c.barra.definir(0); continue; }
      c.tam.innerHTML = "";
      const n = h("span", "0");
      c.tam.append(n);
      UI.contar(n, m.bytes, fmtBytes);
      c.qtd.textContent = `${m.n.toLocaleString("pt-BR")} ${m.n === 1 ? "arquivo" : "arquivos"}`;
      c.barra.definir(100 * m.bytes / maior);
      c.res.textContent = m.recentes ? `${m.recentes} recente(s) mantido(s) (${m.recentes_txt})` : (m.bytes ? "pronto para limpar" : "nada para limpar");
    }
    mostrarDisco(pg, r.disco);
    s.analisando = false;
    s.donut.el.classList.remove("varrendo");
    s.btnAnalisar.classList.remove("girando");
    s.btnAnalisar.querySelector(".rot").textContent = "Analisar";
    s.status.textContent = "Análise concluída. Marque o que quer limpar.";
    botoes(pg);
  }

  function dismPronto(pg, r) {
    const s = pg.s;
    s.dismAnalisando = false;
    if (!r.ok) { s.dism.res.textContent = "Não foi possível analisar: " + r.erro; s.dism.res.className = "lp-res aviso"; }
    else {
      const cab = r.recomendada === true ? "O Windows RECOMENDA a limpeza." : r.recomendada === false ? "O Windows diz que a limpeza não é necessária agora." : "";
      s.dism.res.textContent = (cab ? cab + "\n" : "") + r.linhas.join("\n");
      s.dism.res.className = "lp-res" + (r.recomendada ? " info" : "");
    }
    botoes(pg);
  }

  /* ------------------------------------------------------------------ limpar */
  const selecionados = (pg) => Object.entries(pg.s.cards).filter(([id, c]) => c.chk.input.checked && pg.s.med[id] && pg.s.med[id].n > 0).map(([id]) => id);

  function botoes(pg) {
    const s = pg.s;
    if (!s.dism) return;
    const ids = selecionados(pg), dism = s.dism.chk.input.checked;
    const total = ids.reduce((t, id) => t + s.med[id].bytes, 0);
    const livre = !s.ocupado && !s.analisando;
    s.btnLimpar.querySelector(".rot").textContent = "Limpar selecionados" + (ids.length || dism ? ` (${fmtBytes(total)}${dism ? " + DISM" : ""})` : "");
    s.btnLimpar.disabled = !(livre && (ids.length || dism));
    s.btnAnalisar.disabled = !(livre && !s.dismAnalisando);
    s.dism.chk.input.disabled = s.dismAnalisando || s.ocupado;
    atualizarSel(pg);
  }

  async function limpar(pg) {
    const s = pg.s;
    const ids = selecionados(pg), dism = s.dism.chk.input.checked;
    if (s.ocupado || !(ids.length || dism)) return;
    if (dism && !s.info.admin && !App.info.simular) return UI.informar("Administrador necessário", "O DISM só roda com o app aberto como administrador.");
    const res = await App.api.limpeza_resumo(ids, dism);
    const corpo = h("div", h("div.linhas-res", res.linhas.map(([n, t]) => h("div.linha-res", h("span.i.ok", { html: Icone("limpeza") }), h("div", h("b", n), h("small", t))))),
      dism ? h("div.linha-res", { style: { marginTop: "6px" } }, h("span.i.erro", { html: Icone("escudo") }), h("div", h("b", "DISM: limpeza de componentes"), h("small", "pode levar até 20 min"))) : null,
      h("p", { style: { margin: "14px 0 0", color: "var(--txt)" } }, "Total estimado: ", h("b", res.total_txt)),
      h("div.aviso-caixa" + (res.simular ? "" : ".perigo"), { style: { marginTop: "10px" } }, UI.ico("alerta"),
        h("span", res.simular ? "MODO SIMULAÇÃO: nada será apagado, só registrado no log." : "Isto NÃO tem desfazer. Arquivos em uso serão pulados.")));
    const ok = await UI.modal({ titulo: "Confirmar limpeza", icone: "vassoura", corpo, fecharFora: false, esc: true,
      botoes: [{ texto: "Cancelar", cls: "fantasma", valor: false }, { texto: res.simular ? "Simular limpeza" : "Apagar (sem desfazer)", cls: res.simular ? "primario" : "perigo", valor: true }] });
    if (ok !== true) return;
    const r = await App.api.limpeza_executar(ids, dism);
    if (!r.iniciado) return UI.informar("Administrador necessário", "O DISM só roda com o app aberto como administrador.");
    s.ocupado = true; botoes(pg);
    for (const id of ids) s.cards[id].card.classList.add("limpando");
    const fim = await acompanhar(pg, res.simular);
    s.ocupado = false;
    for (const id of ids) s.cards[id].card.classList.remove("limpando");
    botoes(pg);
    analisar(pg, fim.dism_rodou);
  }

  function acompanhar(pg, simular) {
    return new Promise((resolve) => {
      const barra = UI.barra("hero-barra"), txt = h("div.prog-txt", "Preparando…");
      const area = h("div", barra, txt);
      let pronto = false;
      UI.modal({ titulo: "Limpando…", icone: "vassoura", corpo: area, fecharFora: false, botoes: [{ texto: "Fechar", cls: "primario", acao: (f) => pronto && f(true) }] });
      const modal = document.querySelector("#camada-modal .modal:last-child"), btn = modal.querySelector(".modal-pe .btn");
      btn.disabled = true;
      const offP = Lote.ouvir("limpeza_progresso", (e) => { barra.definir(e.pct); txt.textContent = e.texto; });
      const offI = Lote.ouvir("limpeza_item", (e) => { const c = pg.s.cards[e.id]; if (c) { c.card.classList.remove("limpando"); c.card.classList.add("feito"); } });
      const offF = Lote.ouvir("limpeza_fim", (e) => {
        offP(); offI(); offF();
        barra.definir(100);
        const erro = e.linhas.some(([ok]) => !ok);
        modal.querySelector(".modal-cab h2").lastChild.textContent = e.simular ? "Simulação concluída — nada foi apagado" : `Concluído: ${e.liberado_txt} liberados`;
        area.replaceChildren(UI.linhasResultado(e.linhas));
        void erro;
        pronto = true; btn.disabled = false;
        if (!e.simular) UI.toast(`${e.liberado_txt} liberados`);
        resolve(e);
      });
    });
  }
})();
