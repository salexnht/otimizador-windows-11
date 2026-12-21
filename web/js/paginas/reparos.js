/* Reparos: um card por problema comum. Mesmos passos, confirmações e resultados da interface clássica. */
(function () {
  const h = UI.h;
  const ICONE = { arquivos: "escudo", rede: "dns", dns: "dns", update: "reiniciar", audio: "saude", explorer: "programas", icones: "painel", store: "jogos" };

  App.pagina("reparos", {
    titulo: "Reparos",
    subtitulo: "Correções do próprio Windows para problemas comuns. Cada uma diz o que faz antes de rodar.",
    async montar(el, pg) {
      const s = (pg.s = { ocupado: false, cards: {} });
      const lista = await App.api.reparos_listar();
      el.append(h("div.rp-grade", lista.map((r, i) => card(pg, r, i))));
    },
  });

  function card(pg, r, i) {
    const det = h("div.rp-det", h("p", r.o_que_faz), h("ul", r.passos.map((p) => h("li", p))),
      r.aviso ? h("p.lp-aviso", "⚠ " + r.aviso) : null);
    const btn = h("button.btn.primario", { onclick: () => executar(pg, r) }, UI.ico("reparos"), "Executar");
    const lnk = h("button.link", { onclick: () => { c.classList.toggle("aberto"); lnk.lastChild.textContent = c.classList.contains("aberto") ? "Ocultar" : "O que faz"; } },
      UI.ico("seta_baixo"), h("span", "O que faz"));
    const barra = UI.barra(), txt = h("small.rp-prog", "");
    const c = h("div.card.rp-card.surge", { style: { "--i": Math.min(i, 10) } },
      h("div.rp-cab", h("div.chip-ico" + (r.aviso ? ".aviso" : ""), { html: Icone(ICONE[r.id] || "reparos") }),
        h("div.rp-nome", h("b", r.nome), h("small", r.quando))),
      h("div.aj-selos", UI.selo("⏱ " + r.tempo, "neutro"), r.requer_admin ? UI.selo("Administrador", "info") : null,
        r.requer_reinicio ? UI.selo("Requer reinício", "info") : null),
      h("div.rp-pe", lnk, btn), h("div.rp-rodando", barra, txt), det);
    pg.s.cards[r.id] = { c, btn, barra, txt };
    return c;
  }

  async function executar(pg, r) {
    const s = pg.s;
    if (s.ocupado) return;
    const sim = App.info.simular;
    if (r.requer_admin && !sim && !App.info.admin)
      return UI.informar("Administrador necessário", "Este reparo precisa do app aberto como administrador. Feche e abra o Otimizador de novo (aceite o pedido do Windows).");
    const corpo = h("div", h("p", { style: { margin: "0 0 8px", color: "var(--txt)" } }, r.o_que_faz),
      h("ul.ot-lista", r.passos.map((p) => h("li", p))),
      h("p", { style: { margin: "8px 0 0" } }, "Tempo: " + r.tempo + "." + (r.requer_reinicio ? " Depois será preciso reiniciar o PC." : "")),
      r.aviso ? h("div.aviso-caixa", { style: { marginTop: "10px" } }, UI.ico("alerta"), h("span", r.aviso)) : null,
      sim ? h("p.cmp-aviso", "MODO SIMULAÇÃO: nada será executado, só registrado.") : null);
    const ok = await UI.modal({ titulo: r.nome, icone: "reparos", corpo, fecharFora: false, esc: true,
      botoes: [{ texto: "Cancelar", cls: "fantasma", valor: false }, { texto: sim ? "Simular" : "Executar", cls: "primario", valor: true }] });
    if (ok !== true) return;
    const ini = await App.api.reparo_executar(r.id);
    if (!ini.iniciado) return;
    s.ocupado = true;
    const c = s.cards[r.id];
    for (const x of Object.values(s.cards)) x.btn.disabled = true;
    c.c.classList.add("rodando");
    const offP = Lote.ouvir("reparo_progresso", (e) => { if (e.id === r.id) { c.barra.definir(e.pct); c.txt.textContent = e.texto; } });
    const fim = await new Promise((res) => { const off = Lote.ouvir("reparo_fim", (e) => { if (e.id === r.id) { off(); res(e); } }); });
    offP();
    s.ocupado = false;
    for (const x of Object.values(s.cards)) x.btn.disabled = false;
    c.c.classList.remove("rodando");
    c.c.classList.add(fim.erro || !fim.ok ? "falhou" : "feito");
    setTimeout(() => c.c.classList.remove("feito", "falhou"), 2500);
    const titulo = fim.erro ? "Erro inesperado" : fim.simular ? "Simulação concluída — nada foi executado" : fim.ok ? "Concluído" : "Concluído com falhas (veja abaixo)";
    const botoes = [{ texto: "Fechar", cls: fim.reiniciar ? "" : "primario", valor: 1 }];
    if (fim.reiniciar) botoes.push({ texto: "Reiniciar agora", cls: "primario", icone: "reiniciar", acao: (f) => { f(1); Lote.reiniciar(); } });
    UI.modal({ titulo, icone: fim.erro || !fim.ok ? "alerta" : "check", largo: true, sub: fim.reiniciar ? "Reinicie para concluir." : null,
      corpo: UI.linhasResultado(fim.erro ? [[false, r.nome, fim.erro]] : fim.linhas), botoes });
  }
})();
