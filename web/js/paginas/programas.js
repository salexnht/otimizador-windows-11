/* Programas: lista o que está instalado com a recomendação para o perfil DESTE PC (Hardware Analyzer) e
   desinstala vários de uma vez. Também: "Proteger um programa" (nunca fechar / nunca desinstalar). */
(function () {
  const h = UI.h;
  const NIVEL = {
    recomendado: ["Recomendado desinstalar", "ok"],
    neutro: ["Você decide", "neutro"],
    nao_recomendado: ["Não recomendado", "aviso"],
    bloqueado: ["Não desinstalar", "perigo"],
  };
  const FILTROS = [["recomendado", "Recomendados"], ["todos", "Todos"], ["neutro", "Você decide"],
    ["nao_recomendado", "Não recomendados"], ["bloqueado", "Não desinstalar"]];

  App.pagina("programas", {
    titulo: "Programas",
    subtitulo: "Desinstale vários programas de uma vez. A recomendação muda conforme o perfil deste PC.",
    montar(el, pg) {
      const s = (pg.s = { dados: null, marcados: new Set(), filtro: "recomendado", termo: "", ocupado: false });
      pg.acoes.append(
        h("button.btn", { onclick: () => Protegidos.abrir().then(() => carregar(pg)) }, UI.ico("escudo"), "Proteger um programa"),
        h("button.btn", { onclick: () => carregar(pg) }, UI.ico("reiniciar"), "Atualizar"));
      s.perfil = h("div.pr-perfil.card.surge");
      s.filtros = h("div.pr-filtros");
      s.campoBusca = h("input.pr-busca", { type: "search", placeholder: "Buscar programa…", oninput: (e) => { s.termo = e.target.value.toLowerCase(); lista(pg); } });
      s.marcarRec = h("button.btn.pequeno", { onclick: () => marcarRecomendados(pg) }, "Marcar todos os recomendados");
      s.lista = h("div.pr-lista");
      s.contTxt = h("span");
      s.btn = h("button.btn.perigo", { onclick: () => desinstalar(pg), disabled: true }, UI.ico("x"), "Desinstalar selecionados");
      s.barra = h("div.pr-barra", s.contTxt, s.btn);
      el.append(s.perfil,
        h("div.aviso-caixa.surge", { style: { margin: "14px 0" } }, UI.ico("alerta"),
          h("span", h("b", "Desinstalar não tem desfazer. "),
            "Para ter um programa de volta, só instalando de novo.")),
        h("div.pr-topo", s.filtros, h("div.pr-topo-dir", s.marcarRec, s.campoBusca)), s.lista, s.barra);
      carregar(pg);
    },
    mostrar(pg) { if (pg.s.dados && !pg.s.ocupado) carregar(pg); },
  });

  async function carregar(pg) {
    const s = pg.s;
    s.lista.replaceChildren(UI.carregando("Lendo os programas instalados…"));
    const d = (s.dados = await App.api.programas_listar());
    const ids = new Set(d.programas.filter((p) => !p.travado).map((p) => p.id));
    for (const m of [...s.marcados]) if (!ids.has(m)) s.marcados.delete(m);
    const p = d.perfil;
    s.perfil.replaceChildren(
      h("div.chip-ico" + (p.caixa ? ".aviso" : ""), { html: Icone(p.caixa ? "escudo" : "hardware") }),
      h("div",
        h("b", "Recomendações para: " + p.rotulo),
        h("small", p.conhecido
          ? (p.caixa ? "Modo caixa: o programa de caixa, TEF, banco de dados, acesso remoto, Java e periféricos aparecem como \"Não desinstalar\". Jogos e lazer aparecem como recomendados."
            : p.portatil ? "Notebook: utilitários do fabricante (bateria, teclas, ventoinha) aparecem como não recomendados."
              : "Drivers, bibliotecas e peças do Windows aparecem como \"Não desinstalar\". Propaganda e testes de fábrica aparecem como recomendados.")
          : "Este PC ainda não foi analisado: as recomendações são só as gerais. Analise em Hardware › Visão geral.")));
    if (!d.programas.some((x) => x.nivel === "recomendado") && s.filtro === "recomendado") s.filtro = "todos";
    filtros(pg);
    lista(pg);
  }

  function filtros(pg) {
    const s = pg.s, n = (k) => (k === "todos" ? s.dados.programas.length : s.dados.programas.filter((p) => p.nivel === k).length);
    s.filtros.replaceChildren(...FILTROS.map(([k, rot]) =>
      h("button" + (s.filtro === k ? ".ativo" : ""), { onclick: () => { s.filtro = k; filtros(pg); lista(pg); } }, `${rot} (${n(k)})`)));
  }

  function lista(pg) {
    const s = pg.s;
    const progs = s.dados.programas.filter((p) => (s.filtro === "todos" || p.nivel === s.filtro) &&
      (!s.termo || (p.nome + " " + p.editor).toLowerCase().includes(s.termo)));
    s.lista.replaceChildren(...(progs.length ? progs.map((p, i) => linha(pg, p, i))
      : [h("p.pr-vazio", s.filtro === "recomendado" ? "Nada recomendado para desinstalar neste PC. 👍" : "Nenhum programa aqui.")]));
    barra(pg);
  }

  function linha(pg, p, i) {
    const s = pg.s, bloq = p.nivel === "bloqueado", trav = !!p.travado;
    const chk = UI.marcar(null, s.marcados.has(p.id), (v) => { v ? s.marcados.add(p.id) : s.marcados.delete(p.id); el.classList.toggle("marcado", v); barra(pg); });
    chk.input.disabled = trav;
    const meta = [p.editor, p.versao && "v" + p.versao, p.tamanho_txt, p.data && "instalado em " + p.data].filter(Boolean).join(" · ");
    const [rot, cls] = NIVEL[p.nivel];
    const meu = /^Protegido por você/.test(p.motivo);
    const escudo = p.tipo === "store" ? null : h("button.link.pr-proteger", {
      title: meu ? "Tirar a proteção" : "Nunca desinstalar nem fechar este programa",
      onclick: async () => {
        if (meu) await App.api.protegidos_remover(p.nome);
        else if (!trav) await App.api.protegidos_adicionar({ programa: p.nome, rotulo: p.nome, exes: p.exes });
        else return;
        UI.toast(meu ? "Proteção retirada" : `${p.nome} protegido`, "escudo");
        carregar(pg);
      },
    }, meu ? "Desproteger" : trav ? null : "Proteger");
    const el = h("div.pr-linha.surge" + (bloq ? ".bloq" : "") + (s.marcados.has(p.id) ? ".marcado" : ""), { style: { "--i": Math.min(i, 14) } },
      chk,
      h("div.pr-txt", h("div.pr-nome", h("b", p.nome), p.tipo === "store" ? UI.selo("Store", "info") : null),
        meta ? h("small", meta) : null, h("small.pr-motivo." + cls, p.motivo)),
      h("div.pr-dir", UI.selo(rot, cls),
        trav ? null : h("small.pr-modo", p.modo === "janela" ? "abre o desinstalador dele" : "desinstala sozinho"), escudo));
    return el;
  }

  function barra(pg) {
    const s = pg.s, sel = selecionados(pg);
    const bytes = sel.reduce((a, p) => a + (p.tamanho || 0), 0);
    s.contTxt.textContent = sel.length ? `${sel.length} selecionado(s)` + (bytes ? ` · cerca de ${fmt(bytes)}` : "") : "Marque os programas que quer desinstalar.";
    s.btn.disabled = !sel.length || s.ocupado;
    s.barra.classList.toggle("ativa", !!sel.length);
  }

  const selecionados = (pg) => pg.s.dados ? pg.s.dados.programas.filter((p) => pg.s.marcados.has(p.id) && !p.travado) : [];

  function marcarRecomendados(pg) {
    const s = pg.s;
    s.dados.programas.filter((p) => p.nivel === "recomendado").forEach((p) => s.marcados.add(p.id));
    lista(pg);
  }

  function fmt(b) {
    const u = ["B", "KB", "MB", "GB"]; let i = 0, v = b;
    while (v >= 1024 && i < u.length - 1) { v /= 1024; i++; }
    return v.toLocaleString("pt-BR", { maximumFractionDigits: 1 }) + " " + u[i];
  }

  /* ------------------------------------------------------------------ desinstalar */
  async function desinstalar(pg) {
    const s = pg.s, sel = selecionados(pg);
    if (!sel.length || s.ocupado) return;
    if (!App.info.simular && !App.info.admin) return UI.informar("Administrador necessário", "Para desinstalar programas o app precisa estar rodando como administrador. Feche e abra novamente o Otimizador (aceite o pedido do Windows).");
    const contra = sel.filter((p) => p.nivel === "bloqueado");
    const arriscados = sel.filter((p) => p.nivel === "nao_recomendado");
    const janelas = sel.filter((p) => p.modo === "janela");
    let entendo = null;
    const corpo = h("div",
      contra.length ? h("div.aviso-caixa.perigo", { style: { marginBottom: "12px" } }, UI.ico("alerta"),
        h("span", h("b", `${contra.length} programa(s) marcado(s) como NÃO DESINSTALAR para este PC. `),
          "Tirar pode fazer outro programa, um periférico ou o próprio Windows parar de funcionar.")) : null,
      h("ul.pr-conf", sel.map((p) => h("li", h("b", p.nome), " ", UI.selo(NIVEL[p.nivel][0], NIVEL[p.nivel][1]),
        p.nivel === "bloqueado" || p.nivel === "nao_recomendado" ? h("small.pr-motivo." + NIVEL[p.nivel][1], p.motivo) : null))),
      janelas.length ? h("p.an-nota", `${janelas.length} programa(s) abrem o próprio desinstalador: quando a janela dele aparecer, siga até o fim. O otimizador espera e passa para o próximo.`) : null,
      h("p.an-nota", "Um de cada vez. Para ter um programa de volta, só instalando de novo."));
    if (contra.length || arriscados.length) {
      const partes = [contra.length && `${contra.length} "não desinstalar"`, arriscados.length && `${arriscados.length} não recomendado(s)`].filter(Boolean);
      entendo = UI.marcar(`Entendo os riscos e quero desinstalar mesmo assim (${partes.join(" e ")})`, false, (v) => { btnOk.disabled = !v; }, "perigo");
      corpo.append(entendo);
    }
    const prom = UI.modal({ titulo: `Desinstalar ${sel.length} programa(s)?`, icone: "alerta", largo: true, corpo, fecharFora: false,
      sub: s.dados.simular ? "MODO SIMULAÇÃO: nada será desinstalado, só registrado." : "Não tem desfazer pelo Histórico.",
      botoes: [{ texto: "Cancelar", cls: "fantasma", valor: false }, { texto: s.dados.simular ? "Simular" : "Desinstalar", cls: "perigo", valor: true }] });
    const btnOk = document.querySelector("#camada-modal .modal:last-child .modal-pe").lastElementChild;
    if (entendo) btnOk.disabled = true;
    if ((await prom) !== true) return;

    const r = await App.api.programas_desinstalar(sel.map((p) => p.id));
    if (!r.iniciado) return UI.informar("Não foi possível começar", r.motivo === "admin" ? "Abra o Otimizador como administrador." : "Já há uma desinstalação em andamento.");
    s.ocupado = true; barra(pg);
    const fim = await acompanhar();
    s.ocupado = false;
    s.marcados.clear();
    if (fim.erro) UI.informar("Erro inesperado", fim.erro);
    else {
      UI.modal({ titulo: `${fim.simular ? "Simulação concluída" : "Pronto"}: ${fim.ok} de ${fim.total} desinstalado(s)`, icone: fim.ok === fim.total ? "check" : "alerta", largo: true,
        corpo: UI.linhasResultado(fim.linhas), sub: fim.reiniciar ? "Reinicie o PC para terminar a remoção." : null,
        botoes: [{ texto: "Fechar", cls: "primario", valor: 1 }] });
    }
    carregar(pg);
  }

  function acompanhar() {
    return new Promise((resolve) => {
      const b = UI.barra("hero-barra"), txt = h("div.prog-txt", "Preparando…");
      const cancelar = h("button.btn", { onclick: () => { App.api.programas_cancelar(); cancelar.disabled = true; cancelar.textContent = "Parando depois deste…"; } }, "Cancelar o restante");
      let fechar;
      UI.modal({ titulo: "Desinstalando…", icone: "x", corpo: h("div", b, txt), fecharFora: false, esc: false, botoes: [] });
      const modal = document.querySelector("#camada-modal .modal:last-child");
      modal.append(h("div.modal-pe", cancelar));
      fechar = () => modal.fechar(null);
      const offP = Lote.ouvir("prog_progresso", (e) => { b.definir(e.n ? (100 * e.i) / e.n : 100); txt.textContent = e.texto; });
      const offF = Lote.ouvir("prog_fim", (e) => { offP(); offF(); fechar(); resolve(e); });
    });
  }

  /* ------------------------------------------------------------------ Proteger um programa */
  const Protegidos = {
    async abrir() {
      const lista = h("div.pt-lista");
      const abertos = h("div.pt-abertos", UI.carregando("Lendo os programas abertos…"));
      const pintar = (itens) => lista.replaceChildren(...(itens.length ? itens.map((x) => h("div.pt-item",
        UI.ico("escudo"), h("div", h("b", x.rotulo), h("small", x.programa ? "programa instalado" : x.nome)),
        h("button.link", { onclick: async () => pintar(await App.api.protegidos_remover(x.programa || x.nome)) }, "Tirar")))
        : [h("p.an-nota", "Nenhum programa protegido por você ainda.")]));
      pintar(await App.api.protegidos_listar());
      const add = async (item) => { pintar(await App.api.protegidos_adicionar(item)); UI.toast(`${item.rotulo} protegido`, "escudo"); };
      const corpo = h("div",
        h("p.an-nota", "Um programa protegido nunca é fechado pelo \"Otimizar agora\", nunca sai da inicialização e aparece como \"Não desinstalar\" na aba Programas. " +
          "Use para o programa do caixa (ou qualquer um de trabalho) que o analisador não reconheceu."),
        h("div.secao-tit", "Protegidos"), lista,
        h("div.secao-tit", "Abra o programa e escolha na lista"), abertos,
        h("div.ot-botoes", h("button.btn", { onclick: async () => { const r = await App.api.protegidos_escolher_exe(); if (r.ok) add(r); } }, UI.ico("mais"), "Escolher o .exe…")));
      const prom = UI.modal({ titulo: "Proteger um programa", icone: "escudo", largo: true, corpo, botoes: [{ texto: "Fechar", cls: "primario", valor: 1 }] });
      const ab = await App.api.protegidos_abertos();
      abertos.replaceChildren(...(ab.length ? ab.map((a) => h("div.pt-aberto", h("span", h("b", a.rotulo), h("small", a.nome)),
        h("button.btn.pequeno", { onclick: () => add({ nome: a.nome, rotulo: a.rotulo }) }, "Proteger")))
        : [h("p.an-nota", "Nenhum programa aberto. Abra o programa do caixa e reabra esta janela, ou use \"Escolher o .exe…\".")]));
      return prom;
    },
  };
  window.Protegidos = Protegidos;
})();
