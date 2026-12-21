/* Recomendações: o que o diagnóstico encontrou, com as evidências. Nada é alterado sem um clique; "Aplicar"
   usa o fluxo normal (confirmação, ponto de restauração, backup, sessão no Histórico). */
(function () {
  const h = UI.h;

  App.pagina("recomendacoes", {
    titulo: "Recomendações",
    subtitulo: "O que o diagnóstico encontrou neste PC e por quê. Nada é alterado sem você clicar.",
    montar(el, pg) {
      const s = (pg.s = { abertas: new Set(), detalhes: new Set() });
      s.btn = h("button.btn.primario", { onclick: async () => { await App.api.rec_verificar(); atualizar(pg); } }, UI.ico("busca"), h("span.rot", "Verificar agora"));
      pg.acoes.append(s.btn);
      s.status = h("p.rc-status", "");
      s.corpo = h("div", UI.carregando("Lendo o diagnóstico…"));
      el.append(s.status, s.corpo);
      App.on("diagnostico", () => { if (App.atual === "recomendacoes") atualizar(pg); });
    },
    mostrar(pg) { atualizar(pg); },
  });

  async function atualizar(pg) {
    const s = pg.s, r = await App.api.rec_ler();
    if (r.desligado) { s.status.textContent = "Diagnóstico desativado nesta janela."; s.corpo.replaceChildren(); return; }
    s.estado = r.estado;
    s.status.className = "rc-status" + (r.estado === "erro" ? " aviso" : "");
    s.status.replaceChildren(...(r.estado === "avaliando" ? [h("span.giro"), " Verificando… (a tela continua livre para uso)"]
      : r.estado === "aguardando" ? ["A primeira verificação começa alguns segundos depois de abrir o app, em segundo plano."]
        : r.estado === "erro" ? [`A última verificação falhou: ${r.erro}. As outras abas não são afetadas.`]
          : r.ultima ? [`Última verificação: ${r.ultima} (levou ${r.duracao}, em segundo plano).`] : []));
    s.btn.disabled = r.estado === "avaliando";
    if (!r.recomendacoes) return;
    const c = h("div");
    for (const a of r.avisos) c.append(h("div.aviso-caixa", { style: { marginBottom: "8px" } }, UI.ico("alerta"), h("span", a)));
    const n = r.recomendacoes.length;
    c.append(h("div.card.rc-banner.surge." + (n ? "aviso" : "ok"),
      h("div.rc-banner-ico", { html: Icone(n ? "alerta" : "escudo") }),
      h("div", h("b", n ? `${n} recomendação(ões) merece(m) atenção` : `Nenhum problema identificado nas ${r.n_concluidas} verificações concluídas`),
        h("small", [r.n_pendentes ? `${r.n_pendentes} verificação(ões) ainda não puderam ser concluídas (veja abaixo o motivo de cada uma).` : "",
          n ? "" : "O programa não inventa sugestões: só aparece aqui o que tem evidência."].filter(Boolean).join(" ")))));
    if (n) { c.append(h("div.secao-tit", "Merece atenção")); r.recomendacoes.forEach((x, i) => c.append(card(pg, x, false, i))); }
    if (r.preferencias.length) { c.append(h("div.secao-tit", "Preferências (não são problemas)")); r.preferencias.forEach((x, i) => c.append(card(pg, x, false, i))); }
    if (r.pendentes.length) {
      c.append(h("div.secao-tit", "Ainda não verificado"),
        h("div.card.rc-lista", r.pendentes.map((x) => h("div.rc-li", h("span.luz"), h("div", h("b", x.titulo), h("small", `${x.tipo}: ${x.motivo}`))))));
    }
    if (r.discos.length) {
      c.append(h("div.secao-tit", "Saúde dos discos"),
        h("div.rc-discos", r.discos.map((d, i) => h("div.card.rc-disco.surge", { style: { "--i": i } }, h("div.chip-ico." + (d.cor === "ok" ? "ok" : d.cor === "aviso" ? "aviso" : "azul"), { html: Icone("disco") }),
          h("div", h("b", d.nome), h("div.rc-disco-est", h("span.luz." + (d.cor === "neutro" ? "" : d.cor)), d.estado), d.extra ? h("small", d.extra) : null)))));
    }
    if (r.acoes.length) {
      c.append(h("div.secao-tit", "Ações aplicadas a partir de recomendações"),
        ...r.acoes.map((a) => h("div.card.rc-acao", h("b", a.titulo), a.motivo ? h("small", "Motivo original: " + a.motivo) : null,
          h("small." + a.estado_cor, "Estado: " + a.estado), a.desempenho ? h("small", "Desempenho: " + a.desempenho) : null)));
    }
    recolhivel(pg, c, "info", "Informações", r.informacoes.length, () => r.informacoes.map((x, i) => card(pg, x, true, i)));
    recolhivel(pg, c, "ok", "Verificações concluídas sem achados", r.sem_achados.length,
      () => h("div.card.rc-lista", r.sem_achados.map((t) => h("div.rc-li", h("span.luz.ok"), h("b", t)))));
    recolhivel(pg, c, "ocultas", "Ignoradas, adiadas e silenciadas", r.ocultas.length,
      () => h("div.card.rc-lista", r.ocultas.map((o) => h("div.rc-li", h("span.luz"), h("div", h("b", o.titulo), h("small", o.tipo + (o.motivo ? ` (${o.motivo})` : ""))),
        o.reativar ? h("button.link", { style: { marginLeft: "auto" }, onclick: () => decidir(pg, "reativar", o.chave) }, "Reativar") : null))));
    s.corpo.replaceWith(c);
    s.corpo = c;
  }

  function recolhivel(pg, c, chave, titulo, n, montar) {
    if (!n) return;
    const aberta = pg.s.abertas.has(chave);
    const box = h("div", aberta ? montar() : null);
    const lnk = h("button.link.rc-recolhe", { onclick: () => { pg.s.abertas.has(chave) ? pg.s.abertas.delete(chave) : pg.s.abertas.add(chave); atualizar(pg); } },
      UI.ico(aberta ? "seta_baixo" : "seta"), `${titulo} (${n})`);
    c.append(lnk, box);
  }

  function card(pg, r, compacto, i) {
    const s = pg.s;
    const det = h("div.rc-det");
    const abrir = () => {
      const ab = s.detalhes.has(r.chave);
      det.replaceChildren(...(ab ? [h("p", r.explica), ...r.evidencias_det.map((e) => h("p", "• " + e)),
        r.alternativa ? h("p.aviso", "Outra explicação possível: " + r.alternativa) : null,
        r.nao_sabemos ? h("p", "O que não sabemos: " + r.nao_sabemos) : null, h("p.fraco", `Regra ${r.regra} · item ${r.objeto}`)] : []));
      det.hidden = !ab;
      lnk.lastChild.textContent = ab ? "Ocultar detalhes técnicos" : "Detalhes técnicos";
    };
    const lnk = h("button.link", { onclick: () => { s.detalhes.has(r.chave) ? s.detalhes.delete(r.chave) : s.detalhes.add(r.chave); abrir(); } }, UI.ico("info"), h("span", "Detalhes técnicos"));
    const botoes = h("div.rc-botoes");
    if (r.ajuste && !compacto) botoes.append(h("button.btn.primario", { disabled: s.estado !== "pronto", onclick: () => aplicar(pg, r) }, UI.ico("check"), s.estado === "avaliando" ? "Verificando…" : "Aplicar ajuste…"));
    if (r.pode_decidir) botoes.append(h("button.btn", { onclick: () => ignorar(pg, r) }, "Ignorar"), h("button.btn", { onclick: () => decidir(pg, "adiar", r.chave) }, "Adiar 7 dias"));
    if (r.silenciar) botoes.append(h("button.btn", { onclick: () => decidir(pg, "silenciar", r.chave) }, "Silenciar avisos"));
    botoes.append(h("span", { style: { flex: 1 } }), lnk);
    const el = h("div.card.rc-card.surge" + (r.problema ? "." + r.nivel_cor : ""), { style: { "--i": Math.min(i, 10) } },
      h("div.aj-selos", UI.selo(r.tipo, r.tipo_cor), UI.selo(r.nivel, r.nivel_cor)),
      h("b.rc-tit", r.titulo),
      r.voltou ? h("p.rc-voltou", "↻ Voltou porque a situação mudou: " + r.voltou) : null,
      r.resumo ? h("p.rc-resumo", r.resumo) : null,
      !compacto && r.evidencias.length ? h("div.rc-evid", h("small", "Evidências"), r.evidencias.slice(0, 3).map((e) => h("p", "• " + e))) : null,
      compacto ? r.evidencias.slice(0, 2).map((e) => h("p.rc-ev-c", "• " + e)) : null,
      !compacto ? h("div.rc-meta", [["Sugerido", r.acao], ["Risco", r.risco], ["Pode desfazer", r.desfazer]].filter(([, v]) => v).map(([k, v]) => h("div", h("small", k), h("span", v)))) : null,
      botoes, det);
    abrir();
    return el;
  }

  async function decidir(pg, tipo, chave, motivo) {
    const e = await App.api.rec_decidir(tipo, chave, motivo || null);
    if (e) UI.informar("Não foi possível registrar", e + "\n\nO resto do app continua funcionando.");
    atualizar(pg);
  }

  async function ignorar(pg, r) {
    const campo = h("input", { placeholder: "Motivo (opcional)" });
    const ok = await UI.modal({ titulo: "Ignorar recomendação", icone: "info", fecharFora: false, esc: true,
      corpo: h("div", h("p", { style: { margin: "0 0 10px" } }, "Por que ignorar? (opcional — fica registrado e você pode reativar depois)"), h("label.campo", campo)),
      botoes: [{ texto: "Cancelar", cls: "fantasma", valor: false }, { texto: "Ignorar", cls: "primario", valor: true }] });
    if (ok === true) decidir(pg, "ignorar", r.chave, campo.value.trim());
  }

  async function aplicar(pg, r) {
    const prep = await App.api.rec_preparar(r.chave);
    if (!prep.ok) {
      if (prep.motivo === "indisponivel") UI.informar("Ajuste indisponível", "O ajuste ligado a esta recomendação não está disponível.");
      return;
    }
    const res = await Lote.executar("catalogo", [{ id: prep.ajuste, aplicar: true }], "Recomendação: " + prep.titulo);
    if (!res) App.api.rec_cancelar(prep.ajuste);
    atualizar(pg);
  }
})();
