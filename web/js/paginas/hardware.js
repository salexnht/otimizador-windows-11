/* Hardware (Visão geral, Processador, Placa de vídeo, Memória RAM, Armazenamento, Rede) — somente leitura.
   O monitor só lê enquanto a aba está visível e a janela não está minimizada (igual à clássica). */
(function () {
  const h = UI.h;
  const ABAS = {
    visao: { titulo: "Hardware", sub: "Estado do PC em tempo real — somente leitura. Avisos são informativos, não diagnósticos.", extras: 5 },
    cpu: { titulo: "Processador", sub: "Uso por núcleo, clock real, temperatura e quem está consumindo — somente leitura.", extras: 5 },
    gpu: { titulo: "Placa de vídeo", sub: "Uso, VRAM, temperatura, clock e driver de cada GPU — somente leitura.", extras: 30 },
    ram: { titulo: "Memória RAM", sub: "Uso real x cache, memória comprometida, módulos e quem mais usa — somente leitura.", extras: 10 },
    armazenamento: { titulo: "Armazenamento", sub: "Discos, saúde, TRIM, espaço e atividade — somente leitura.", extras: 30 },
    rede: { titulo: "Rede", sub: "Adaptadores, tráfego e teste de latência sob demanda — somente leitura, sem ajustes.", extras: 30 },
  };
  const ICONE = { cpu: "hardware", gpu: "jogos", ram: "memoria", disco: "disco", rede: "dns", sistema: "info", app: "foguete" };

  for (const [aba, cfg] of Object.entries(ABAS)) {
    App.pagina(aba, {
      titulo: cfg.titulo, subtitulo: cfg.sub,
      montar(el, pg) { montar(el, pg, aba); },
      mostrar(pg) { ligar(pg); },
      ocultar(pg) { desligar(pg); },
    });
  }
  document.addEventListener("visibilitychange", () => {
    const pg = App.inst[App.atual];
    if (!pg || !ABAS[pg.chave]) return;
    document.hidden ? desligar(pg) : ligar(pg);
  });

  /* ------------------------------------------------------------------ montagem */
  function montar(el, pg, aba) {
    const s = (pg.s = { aba, cards: {}, periodo: "1 h", graficos: {}, timer: 0, extrasEm: 0, extrasRodando: false });
    s.falha = h("div.aviso-caixa", { hidden: true, style: { marginBottom: "10px" } });
    el.append(s.falha);
    if (aba === "visao") {
      s.avisos = h("div.hw-avisos", h("p.aj-din-txt", "Observando… os avisos precisam de pelo menos 1 minuto de dados."));
      el.append(s.avisos);
    } else {
      s.info = h("div.card.hw-info.surge", UI.carregando("Lendo o inventário…"));
      el.append(h("div.secao-tit", "Este equipamento"), s.info);
      App.api.hw_info(aba).then((r) => mostrarInfo(pg, r));
    }
    s.grade = h("div.hw-grade");
    el.append(h("div.secao-tit", "Ao vivo"), s.grade);

    if (aba === "cpu") {
      s.nucleos = h("div.hw-nucleos"); s.nucTxt = h("small"); s.termico = h("small");
      el.append(h("div.secao-tit", "Uso por núcleo lógico"), h("div.card.hw-bloco", s.nucleos, s.nucTxt, s.termico));
      s.tabProc = h("div"); el.append(h("div.secao-tit", "Quem está usando a CPU agora (atualiza a cada 5 s)"), h("div.card.hw-bloco", s.tabProc));
    }
    if (aba === "ram") {
      s.tabProc = h("div");
      el.append(h("div.secao-tit", "Quem mais usa memória (atualiza a cada 10 s)"),
        h("div.card.hw-bloco", h("small", "RAM em cache não aparece aqui: é memória que o Windows reaproveita e libera sozinho."), s.tabProc));
    }
    if (aba === "armazenamento") {
      s.tabSaude = h("div", UI.carregando("Lendo os contadores SMART…")); s.trim = h("small");
      s.vols = h("div.hw-vols");
      el.append(h("div.secao-tit", "Saúde detalhada (contadores SMART do Windows)"), h("div.card.hw-bloco", s.tabSaude, s.trim),
        h("div.secao-tit", "Espaço por unidade"), s.vols);
    }
    if (aba === "rede") {
      s.cfg = h("small", "Lendo…");
      s.btnTeste = h("button.btn.primario", { onclick: () => testar(pg) }, UI.ico("dns"), h("span.rot", "Testar agora"));
      s.tabPing = h("div");
      el.append(h("div.secao-tit", "Configuração"), h("div.card.hw-bloco", s.cfg),
        h("div.secao-tit", "Teste de latência, jitter e perda (sob demanda)"),
        h("div.card.hw-bloco", h("small", "Envia 20 pings ao seu roteador (gateway) e 20 ao servidor público 1.1.1.1. Só mede; nada é alterado. Leva cerca de 20 s."), h("div", s.btnTeste), s.tabPing));
      App.on("rede_teste", (e) => { s.btnTeste.disabled = false; s.btnTeste.classList.remove("girando"); s.btnTeste.querySelector(".rot").textContent = "Testar de novo"; s.tabPing.replaceChildren(tabela(e)); });
    }
    if (aba === "visao") {
      s.sens = h("div.card.hw-bloco", { hidden: true });
      const lnk = h("button.link.rc-recolhe", { onclick: () => { s.sens.hidden = !s.sens.hidden; lnk.firstChild.replaceWith(UI.ico(s.sens.hidden ? "seta" : "seta_baixo")); } },
        UI.ico("seta"), "Sensores: estado de cada fonte de dados");
      s.sistema = h("div.hw-grade"); s.discos = h("div.hw-grade");
      s.hora = h("small.hw-hora", "");
      const btn = h("button.btn", { onclick: () => lerSistema(pg) }, UI.ico("reiniciar"), "Atualizar");
      pg.acoes.append(s.hora, btn);
      el.prepend(Analise.cartao());
      el.append(lnk, s.sens, h("div.secao-tit", "Sistema"), s.sistema, h("div.secao-tit", "Espaço nos discos"), s.discos);
      lerSistema(pg);
    }
    if (aba !== "visao") {
      s.seg = h("div.hw-seg", ["1 h", "24 h", "7 dias"].map((p) => h("button" + (p === s.periodo ? ".ativo" : ""), { onclick: (ev) => {
        s.periodo = p; for (const b of s.seg.children) b.classList.toggle("ativo", b === ev.currentTarget); s.extrasEm = 0; extras(pg);
      } }, p)));
      s.hist = h("div.hw-hist", h("p.aj-din-txt", "Aguardando os sensores…"));
      el.append(h("div.hw-hist-cab", h("div.secao-tit", { style: { margin: 0 } }, "Histórico (mínimo, média e pico)"), s.seg), s.hist);
    }
  }

  function ligar(pg) {
    const s = pg.s;
    if (document.hidden) return;
    clearInterval(s.timer);
    tick(pg);
    s.timer = setInterval(() => tick(pg), 1000);
  }
  function desligar(pg) { clearInterval(pg.s.timer); pg.s.timer = 0; App.api.hw_parar(pg.s.aba); }

  async function tick(pg) {
    const s = pg.s;
    if (s.lendo) return;
    s.lendo = true;
    try {
      const r = await App.api.hw_vivo(s.aba);
      vivo(pg, r);
      if (s.aba === "visao" && s.uptimeEl) s.uptimeEl.textContent = await App.api.hw_uptime();
    } finally { s.lendo = false; }
    if (!s.extrasRodando && Date.now() - s.extrasEm >= ABAS[s.aba].extras * 1000) extras(pg);
  }

  /* ------------------------------------------------------------------ ao vivo */
  function vivo(pg, r) {
    const s = pg.s;
    if (r.sem_vivo && !r.cards.length) { s.grade.replaceChildren(h("p.aj-din-txt", "Sem leitura ao vivo: " + r.sem_vivo)); return; }
    r.cards.forEach((c, i) => {
      let k = s.cards[c.grupo];
      if (!k) {
        const base = c.grupo.split(".")[0];
        k = s.cards[c.grupo] = { val: h("span.num", "—"), un: h("small"), rot: h("div.hw-rot"), sec: h("div.hw-sec"),
          med: c.pct !== undefined ? UI.medidor(64, 6) : null, graf: c.serie ? h("div.hw-graf") : null, gtit: c.serie ? h("small.hw-gtit", c.serie_titulo) : null };
        k.el = h("div.card.hw-card.surge", { style: { "--i": Math.min(i, 9) } },
          h("div.hw-card-cab", h("div.chip-ico.azul", { html: Icone(ICONE[base] || "hardware") }), h("b", c.titulo)),
          h("div.hw-card-meio", h("div", h("div.hw-val", k.val, k.un), k.rot), k.med), k.graf, k.gtit, k.sec);
        s.grade.append(k.el);
      }
      if (k.val.textContent !== c.valor) k.val.textContent = c.valor;
      k.un.textContent = c.ok ? " " + c.unidade : "";
      k.rot.textContent = c.rotulo;
      k.rot.className = "hw-rot" + (c.cor ? " " + c.cor : "");
      if (k.med && c.pct !== undefined) { k.med.definir(c.pct); k.med.centro.textContent = Math.round(c.pct) + "%"; }
      if (k.graf) k.graf.innerHTML = linha(c.serie, c.escala_max);
      k.sec.replaceChildren(...c.sec.map((x) => h("div" + (x.cor ? "." + x.cor : ""), h("span", x.t), h("b", x.v))));
    });
    if (r.cpu) {
      if (r.cpu.nucleos) {
        if (s.nucleos.childElementCount !== r.cpu.nucleos.length) s.nucleos.replaceChildren(...r.cpu.nucleos.map(() => h("div.hw-nuc", h("i"))));
        r.cpu.nucleos.forEach((u, i) => { const b = s.nucleos.children[i].firstChild; b.style.height = Math.max(2, u) + "%"; b.className = u >= 95 ? "quente" : ""; });
        s.nucTxt.textContent = r.cpu.nucleos_txt;
      }
      if (r.cpu.termico) { s.termico.textContent = r.cpu.termico[0]; s.termico.className = r.cpu.termico[1] ? "aviso" : ""; }
    }
  }

  function linha(serie, max) {
    if (!serie || serie.length < 2) return "";
    const W = 260, H = 46, n = 60;
    const top = max || Math.max(1, ...serie) * 1.15;
    const pts = serie.map((v, i) => [W * (n - serie.length + i) / (n - 1), H - 3 - (H - 6) * Math.min(1, v / top)]);
    const d = pts.map((p, i) => (i ? "L" : "M") + p[0].toFixed(1) + " " + p[1].toFixed(1)).join(" ");
    return `<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none"><defs><linearGradient id="hwg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#8B5CF6" stop-opacity=".35"/><stop offset="1" stop-color="#8B5CF6" stop-opacity="0"/></linearGradient></defs>
      <path d="${d} L${pts[pts.length - 1][0]} ${H} L${pts[0][0]} ${H} Z" fill="url(#hwg)"/><path d="${d}" fill="none" stroke="#A78BFA" stroke-width="2" vector-effect="non-scaling-stroke"/></svg>`;
  }

  /* ------------------------------------------------------------------ inventário e coletas */
  function mostrarInfo(pg, r) {
    const s = pg.s;
    if (r.erro) { s.info.replaceChildren(h("p.cmp-aviso", r.erro)); return; }
    const c = [];
    if (r.chips) c.push(h("div.hw-chips", r.chips.map(([k, v]) => h("div", h("small", k), h("b", v)))));
    if (r.texto) c.push(h("p.aj-din-txt", r.texto));
    if (r.titulo) c.push(h("b", { style: { display: "block", marginBottom: "8px" } }, r.titulo));
    if (r.gpus) c.push(...r.gpus.map((g) => h("div.hw-gpu" + (g.virtual ? ".virtual" : ""), h("div.chip-ico.azul", { html: Icone("jogos") }),
      h("div", h("b", g.nome), h("small", g.sub), g.url ? h("button.link", { onclick: () => App.api.abrir_url(g.url) }, "Abrir o site oficial de drivers ↗") : null))));
    if (r.tabela) c.push(tabela(r.tabela));
    if (r.nota) c.push(h("small.hw-nota", r.nota));
    s.info.replaceChildren(...c);
  }

  async function extras(pg) {
    const s = pg.s;
    s.extrasRodando = true;
    let r;
    try { r = await App.api.hw_extras(s.aba, s.periodo); } catch (e) { r = { falha: String(e) }; }
    s.extrasRodando = false; s.extrasEm = Date.now();
    s.falha.hidden = !r.falha;
    if (r.falha) s.falha.replaceChildren(UI.ico("alerta"), h("span", `Parte das informações desta aba não pôde ser lida agora (${r.falha}). O resto continua funcionando; nova tentativa em instantes.`));
    if (r.historico_erro) s.hist.replaceChildren(h("p.cmp-aviso", `Histórico indisponível agora: ${r.historico_erro} (o resto da aba continua).`));
    else if (r.historico && r.historico.length) s.hist.replaceChildren(...r.historico.map((g) => grafico(g, s.periodo)));
    if (r.falha) return;
    if (r.tabelas && r.tabelas.proc) s.tabProc.replaceChildren(tabela(r.tabelas.proc));
    if (r.tabelas && r.tabelas.saude) s.tabSaude.replaceChildren(tabela(r.tabelas.saude));
    if (r.trim) { s.trim.textContent = r.trim[0]; s.trim.className = r.trim[1]; }
    if (r.volumes) s.vols.replaceChildren(...r.volumes.map((v) => {
      const b = UI.barra(v.cor === "aviso" ? "aviso" : "");
      b.definir(v.usado_pct);
      return h("div.card.hw-vol", h("div.hw-vol-cab", h("div.chip-ico.azul", { html: Icone("disco") }), h("b", v.letra + " "), h("small", v.fs)),
        b, h("div.hw-vol-pe", h("span", `${v.livre} livres de ${v.total}`), h("span" + (v.cor ? "." + v.cor : ""), v.situacao)));
    }));
    if (r.cfg) { s.cfg.textContent = r.cfg[0]; s.cfg.className = r.cfg[1]; }
    if (r.avisos) mostrarAvisos(pg, r.avisos);
    if (r.sensores) s.sens.replaceChildren(h("small.hw-nota", "INDISPONÍVEL = o recurso não existe neste PC ou falta permissão (não é mais lido). SUSPENSO = falhou várias vezes seguidas; pausa temporária, volta a tentar sozinho. ERRO = a última leitura falhou; tenta de novo no próximo ciclo."),
      ...r.sensores.map((x) => h("div.hw-sensor", h("span.luz." + (x.cor === "fraco" ? "" : x.cor)), h("div", h("b", x.nome + ": "), h("span", x.status), h("small", " — " + x.info + (x.motivo ? " — " + x.motivo : ""))))));
  }

  function mostrarAvisos(pg, lista) {
    const s = pg.s;
    if (!lista.length) { s.avisos.replaceChildren(h("div.card.hs-vazio", h("div.chip-ico.ok", { html: Icone("check") }), "Nenhuma situação fora do comum nos últimos minutos.")); return; }
    s.avisos.replaceChildren(...lista.map((a) => h("div.aviso-caixa" + (a.nivel === "aviso" ? "" : ".info"), { style: { marginBottom: "8px" } }, UI.ico(a.nivel === "aviso" ? "alerta" : "info"),
      h("div", h("b", a.titulo + " "), UI.selo("informativo", "neutro"), h("div", { style: { color: "var(--txt)", marginTop: "4px" } }, a.detalhe)))));
  }

  function tabela(t) {
    return h("div.tabela", h("div.tr.cab", t.colunas.map((c) => h("span", c))),
      t.linhas.map((l, i) => h("div.tr" + (t.cores && t.cores[i] ? "." + t.cores[i] : ""), l.map((c) => h("span", { title: c }, c)))));
  }

  function grafico(g, periodo) {
    const W = 900, H = 150, P = { 0: 0 };
    void P;
    const pts = g.pontos;
    const caixa = h("div.card.hw-grafico", h("div.hw-gcab", h("b", g.titulo), h("small", g.unidade ? `(${g.unidade})` : "")));
    if (!pts.length) { caixa.append(h("small.hw-nota", g.rodape)); return caixa; }
    const agora = Date.now() / 1000, per = { "1 h": 3600, "24 h": 86400, "7 dias": 604800 }[periodo];
    const top = g.escala_max || Math.max(1, ...pts.map((p) => p[3])) * 1.15;
    const X = (t) => W * (1 - (agora - t) / per), Y = (v) => H - 4 - (H - 10) * Math.min(1, v / top);
    const faixa = "M" + pts.map((p) => `${X(p[0]).toFixed(1)} ${Y(p[3]).toFixed(1)}`).join(" L") + " L" + pts.slice().reverse().map((p) => `${X(p[0]).toFixed(1)} ${Y(p[2]).toFixed(1)}`).join(" L") + " Z";
    const media = "M" + pts.map((p) => `${X(p[0]).toFixed(1)} ${Y(p[1]).toFixed(1)}`).join(" L");
    const eixo = [0.25, 0.5, 0.75].map((k) => `<line x1="0" x2="${W}" y1="${(H - 4 - (H - 10) * k).toFixed(1)}" y2="${(H - 4 - (H - 10) * k).toFixed(1)}" stroke="rgba(140,160,255,.08)"/>`).join("");
    const svg = h("div.hw-gsvg");
    svg.innerHTML = `<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">${eixo}<path d="${faixa}" fill="rgba(139,92,246,.16)"/><path d="${media}" fill="none" stroke="#8DB8FF" stroke-width="2" vector-effect="non-scaling-stroke"/></svg>
      <span class="hw-gmax">${(top).toLocaleString("pt-BR", { maximumFractionDigits: 0 })}</span>`;
    caixa.append(svg, h("small.hw-nota", g.rodape));
    return caixa;
  }

  async function lerSistema(pg) {
    const s = pg.s;
    s.hora.textContent = "Atualizando…";
    const r = await App.api.hw_sistema();
    if (r.erro) { s.hora.textContent = "Erro: " + r.erro; s.hora.className = "hw-hora perigo"; return; }
    s.hora.textContent = "Atualizado às " + r.hora; s.hora.className = "hw-hora";
    const card = (i, n) => {
      const cor = { ok: "ok", aviso: "aviso", risco: "perigo", indisponivel: "neutro" }[i.nivel] || "";
      const val = h("div.hw-sis-val", i.valor);
      if (i.chave === "uptime") s.uptimeEl = val;
      const b = i.progresso != null ? UI.barra(cor === "aviso" ? "aviso" : cor === "ok" ? "ok" : "") : null;
      if (b) b.definir(i.progresso * 100);
      return h("div.card.hw-sis.surge" + (cor === "perigo" ? ".perigo" : cor === "aviso" ? ".aviso" : ""), { style: { "--i": Math.min(n, 10) } },
        h("small", i.titulo), val, b, i.detalhe ? h("small.hw-sis-det", i.detalhe) : null);
    };
    s.sistema.replaceChildren(...r.sistema.map(card));
    s.discos.replaceChildren(...r.discos.map(card));
  }

  function testar(pg) {
    const s = pg.s;
    s.btnTeste.disabled = true; s.btnTeste.classList.add("girando"); s.btnTeste.querySelector(".rot").textContent = "Testando…";
    s.tabPing.replaceChildren(UI.carregando("Enviando pings (cerca de 20 s)…"));
    App.api.hw_testar_rede();
  }
})();
