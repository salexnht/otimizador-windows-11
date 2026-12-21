/* Histórico: estado real de cada alteração, conflitos, sessões, exportação, ponto de restauração e log.
   Mesmas regras de segurança da clássica: "Desfazer tudo" ignora o que foi alterado fora do app; restaurar
   um item alterado fora só com confirmação explícita. */
(function () {
  const h = UI.h;
  const COR = { aplicada: "ok", pendente_reinicio: "info", externo_modificado: "aviso", falhou: "perigo", desconhecido: "neutro", conflito_recuperacao: "perigo" };

  App.pagina("historico", {
    titulo: "Histórico",
    subtitulo: "Tudo o que o app alterou: estado real, sessões e desfazer individual, por sessão ou total.",
    montar(el, pg) {
      const s = (pg.s = { ocupado: false, carregando: false, dados: null });
      s.btnTudo = h("button.btn.perigo", { onclick: () => desfazerTudo(pg), disabled: true }, UI.ico("reiniciar"), h("span.rot", "Desfazer tudo"));
      s.btnExp = h("button.btn", { onclick: () => exportar(), disabled: true }, "Exportar JSON");
      s.btnAtual = h("button.btn", { onclick: () => recarregar(pg), title: "Atualizar" }, UI.ico("reiniciar"));
      pg.acoes.append(s.btnAtual, s.btnExp, s.btnTudo);
      s.avisos = h("div");
      s.ponto = h("div.hs-ponto-txt", "Último ponto de restauração: lendo…");
      s.itens = h("div.hs-lista");
      s.secItens = h("div.secao-tit", "Alterações ativas");
      s.sessoes = h("div.hs-linha-tempo");
      s.secSessoes = h("div.secao-tit", "Sessões");
      s.log = h("pre.hs-log", "");
      s.soErros = UI.marcar("Só erros", false, () => mostrarLog(pg));
      el.append(s.avisos,
        h("div.card.hs-ponto.surge", h("div.chip-ico.ok", { html: Icone("escudo") }), h("div", h("b", "Restauração do Sistema"), s.ponto),
          h("button.btn", { onclick: async () => { const e = await App.api.abrir_restauracao(); if (e) UI.informar("Erro", "Não foi possível abrir a Restauração do Sistema: " + e); } }, "Abrir Restauração do Sistema")),
        s.secItens, s.itens, s.secSessoes, s.sessoes,
        h("div.hs-log-cab", h("div.secao-tit", { style: { margin: 0 } }, "Log (mais recentes primeiro)"), h("div", { style: { display: "flex", gap: "14px", alignItems: "center" } }, s.soErros,
          h("button.btn", { onclick: async () => { const e = await App.api.abrir_log(); if (e) UI.informar("Erro", "Não foi possível abrir o log: " + e); } }, "Abrir log.txt"))),
        h("div.card", { style: { padding: "4px" } }, s.log));
    },
    mostrar(pg) { recarregar(pg); },
  });

  async function recarregar(pg) {
    const s = pg.s;
    if (s.carregando || s.ocupado) return;
    s.carregando = true; botoes(pg);
    s.btnAtual.classList.add("girando");
    if (!s.dados) s.itens.replaceChildren(UI.carregando("Lendo o histórico e o estado real de cada item…"));
    const d = (s.dados = await App.api.hist_ler());
    s.carregando = false;
    s.btnAtual.classList.remove("girando");
    const av = [...d.avisos]; if (d.erro) av.push("Erro ao ler o histórico: " + d.erro);
    s.avisos.replaceChildren(...av.map((a) => h("div.aviso-caixa.surge", { style: { marginBottom: "10px" } }, UI.ico("alerta"), h("span", a))));
    s.ponto.textContent = d.ponto ? `Último ponto: "${d.ponto.descricao}" — ${d.ponto.data}. Restaurar um ponto volta o Windows inteiro (registro, serviços, drivers) para aquele momento. Seus arquivos pessoais não são afetados.`
      : "Nenhum ponto de restauração encontrado (ou a Proteção do Sistema está desligada / o app não é administrador).";
    s.ponto.classList.toggle("aviso", !d.ponto);

    s.secItens.textContent = `Alterações ativas (${d.itens.length})`;
    s.itens.replaceChildren(...(d.itens.length ? d.itens.map((it, i) => linhaItem(pg, it, i))
      : [h("div.card.hs-vazio", h("div.chip-ico.ok", { html: Icone("check") }), "Nenhuma alteração ativa: tudo está como antes do app.")]));

    s.secSessoes.textContent = d.sessoes.length ? `Sessões (últimas ${d.sessoes.length})` : "Sessões";
    s.sessoes.replaceChildren(...(d.sessoes.length ? d.sessoes.map((x, i) => linhaSessao(pg, x, i)) : [h("p.aj-din-txt", d.sem_sessoes_txt || "")]));
    mostrarLog(pg);
    botoes(pg);
  }

  function linhaItem(pg, it, i) {
    const acoes = h("div.hs-acoes");
    const b = (t, fn, cls = "") => h("button.btn" + (cls ? "." + cls : ""), { onclick: fn }, t);
    if (it.acao === "conflito") acoes.append(b("Escolher versão", () => escolherVersao(pg, it), "perigo"));
    else if (it.acao === "esquecer") acoes.append(b("Esquecer", () => esquecer(pg, it)));
    else if (it.acao === "externo") acoes.append(b("Restaurar original", () => restaurarForcado(pg, it), "perigo"), b("Manter como está", () => aceitar(pg, it)));
    else acoes.append(b("Desfazer", () => desfazer(pg, [it.id])));
    return h("div.card.hs-item.surge" + (it.estado === "externo_modificado" ? ".externo" : it.risco === "alto" ? ".risco-alto" : ""), { style: { "--i": Math.min(i, 12) } },
      h("div.hs-txt", h("div", h("b", it.nome), " ", UI.selo(it.estado_nome, COR[it.estado] || "neutro")),
        h("small" + (it.estado === "externo_modificado" ? ".aviso" : ""), it.detalhe)), acoes);
  }

  function linhaSessao(pg, x, i) {
    const cls = x.status === "concluida" ? "ok" : x.status === "concluida_com_falhas" ? "aviso" : x.status === "em_andamento" ? "info" : "neutro";
    const txt = [x.descricao, `${x.ok}/${x.total} com sucesso`, x.status_nome, x.ponto].filter(Boolean).join("  ·  ")
      + (x.ativos.length ? `  ·  ${x.ativos.length} alteração(ões) desta sessão ainda ativa(s)` : "");
    return h("div.hs-sessao.surge", { style: { "--i": Math.min(i, 12) } }, h("span.hs-ponto-tl." + cls),
      h("div.card.hs-sessao-card", h("div.hs-txt", h("div", h("b", `Sessão #${x.id}`), h("span.hs-quando", ` — ${x.quando} — ${x.origem}`), x.simulacao ? UI.selo("Simulação", "aviso") : null), h("small", txt)),
        x.ativos.length && !x.simulacao ? h("button.btn", { onclick: () => desfazerSessao(pg, x) }, `Desfazer sessão (${x.ativos.length})`) : null));
  }

  async function mostrarLog(pg) {
    const linhas = await App.api.hist_log(pg.s.soErros.input.checked);
    pg.s.log.textContent = linhas.length ? linhas.join("\n") : "(vazio)";
  }

  function reversiveis(pg) {
    const ok = [], conflito = [];
    for (const it of (pg.s.dados || {}).itens || []) {
      if (it.acao === "esquecer" || it.acao === "conflito") continue;
      (it.acao === "externo" ? conflito : ok).push(it);
    }
    return [ok, conflito];
  }

  function botoes(pg) {
    const s = pg.s, [ok] = reversiveis(pg), livre = !s.ocupado && !s.carregando;
    s.btnTudo.querySelector(".rot").textContent = `Desfazer tudo (${ok.length})`;
    s.btnTudo.disabled = !(ok.length && livre);
    s.btnAtual.disabled = !livre;
    s.btnExp.disabled = !(livre && s.dados && s.dados.exportar);
  }

  async function desfazer(pg, ids, forcar = false, origem = "Histórico") {
    const s = pg.s;
    if (s.ocupado) return;
    s.ocupado = true; botoes(pg);
    await Lote.executar("historico", ids.map((id) => ({ id, aplicar: false })), origem, forcar);
    s.ocupado = false;
    recarregar(pg);
  }

  async function desfazerTudo(pg) {
    const [ok, conflito] = reversiveis(pg);
    if (!ok.length) return;
    let msg = `${ok.length} alteração(ões) voltarão ao valor original salvo pelo app. Na próxima tela você vê a lista completa antes de confirmar.`;
    if (conflito.length) msg += `\n\n${conflito.length} item(ns) alterado(s) fora do app NÃO entram (para não sobrescrever mudanças feitas por você ou por outro programa). Resolva-os individualmente.`;
    if (await UI.perguntar("Desfazer tudo?", msg, "Continuar", "Cancelar")) desfazer(pg, ok.map((x) => x.id));
  }

  async function desfazerSessao(pg, x) {
    const itens = Object.fromEntries(pg.s.dados.itens.map((i) => [i.id, i]));
    const validos = x.ativos.filter((id) => itens[id] && itens[id].acao !== "esquecer");
    const conflito = validos.filter((id) => itens[id].acao === "externo");
    const ids = validos.filter((id) => !conflito.includes(id) && itens[id].acao !== "conflito");
    if (!ids.length) return UI.informar("Nada a desfazer", "Os itens desta sessão que ainda estão ativos foram alterados fora do app. Resolva-os individualmente.");
    let msg = `Desfazer as ${ids.length} alteração(ões) ainda ativas da sessão #${x.id} (${x.quando})?`;
    if (conflito.length) msg += `\n\n${conflito.length} item(ns) alterado(s) fora do app ficam de fora.`;
    if (await UI.perguntar("Desfazer sessão", msg, "Continuar", "Cancelar")) desfazer(pg, ids, false, `Histórico (desfazer sessão #${x.id})`);
  }

  async function restaurarForcado(pg, it) {
    if (await UI.perguntar("Restaurar o valor original?", `"${it.nome}" foi alterado FORA do app depois de aplicado (por você, pelo Windows ou por outro programa).\n\nRestaurar agora vai SOBRESCREVER essa mudança e voltar ao valor que existia antes do app. Tem certeza?`, "Restaurar mesmo assim", "Cancelar", true))
      desfazer(pg, [it.id], true, "Histórico (restauração confirmada)");
  }

  async function aceitar(pg, it) {
    if (await UI.perguntar("Manter como está?", `O app vai parar de controlar "${it.nome}" e deixar a configuração como está agora. O valor original continua guardado no histórico (exportável), mas o item sai da lista de desfazer. Nada é alterado no Windows.`, "Manter como está", "Cancelar")) {
      await App.api.hist_aceitar(it.id); recarregar(pg);
    }
  }

  async function esquecer(pg, it) {
    if (await UI.perguntar("Esquecer este item?", `"${it.nome}" sai da lista de alterações ativas. O registro continua no histórico. Nada é alterado no Windows.`, "Esquecer", "Cancelar")) {
      await App.api.hist_esquecer(it.id, it.nome); recarregar(pg);
    }
  }

  async function escolherVersao(pg, it) {
    const c = await App.api.hist_conflito(it.id);
    if (!c) return UI.informar("Conflito", "Este conflito já foi resolvido. Atualize a tela.");
    let escolha = null;
    const corpo = h("div", h("p", { style: { margin: "0 0 12px" } }, "Depois de uma recuperação, as fontes abaixo discordam sobre este item. O app não escolhe sozinho. Escolher só define o que o histórico guarda; nada muda no Windows. Em geral, as fontes que concordam entre si e a mais recente são as mais confiáveis."),
      h("div.conf-lista", c.versoes.map((v, i) => h("div.conf-item", h("div.conf-cab", h("b", v.fonte), h("button.btn.primario", { style: { marginLeft: "auto", height: "32px" }, onclick: () => { escolha = i; document.querySelector("#camada-modal .modal:last-child").fechar(true); } }, "Usar esta versão")),
        h("p.conf-cons.neutro", v.situacao + "\nOriginal guardado: " + v.original)))));
    await UI.modal({ titulo: `Qual versão de "${it.nome}" está correta?`, icone: "alerta", largo: true, corpo, botoes: [{ texto: "Decidir depois", cls: "fantasma", valor: null }] });
    if (escolha == null) return;
    await App.api.hist_resolver(c.id, escolha, it.id);
    recarregar(pg);
  }

  async function exportar() {
    const r = await App.api.hist_exportar();
    if (!r.ok) return UI.informar("Erro", "Não foi possível exportar: " + r.erro);
    if (await UI.perguntar("Histórico exportado", `Arquivo salvo em:\n${r.caminho}\n\nDeseja abrir a pasta?`, "Abrir pasta", "Fechar")) App.api.abrir_pasta(r.caminho);
  }
})();
