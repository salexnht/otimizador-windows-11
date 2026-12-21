/* Aplicar/desfazer um lote de ajustes: confirmação (com riscos e o que muda) → progresso → resultado.
   Mesmo conteúdo da interface clássica; quem aplica é o core (ponto de restauração + backup + histórico). */
(function () {
  const h = UI.h;
  const RISCO = { baixo: ["Risco baixo", "ok"], medio: ["Risco médio", "aviso"], alto: ["Risco alto", "perigo"] };

  async function confirmar(previa) {
    const n = previa.itens.length;
    let entendo = null;
    const lista = h("div.conf-lista", previa.itens.map((it, i) => {
      const [rt, rc] = RISCO[it.risco] || RISCO.baixo;
      return h("div.conf-item.surge", { style: { "--i": Math.min(i, 10) } },
        h("div.conf-cab", UI.selo(it.aplicar ? "Aplicar" : "Desfazer", it.aplicar ? "info" : "neutro"), h("b", it.nome), UI.selo(rt, rc)),
        it.aplicar ? [h("ul", (it.passos || []).map((p) => h("li", p))),
          h("p.conf-cons." + (it.risco === "alto" ? "perigo" : "aviso"), "Consequência: " + it.consequencia)]
          : h("p.conf-cons." + (it.sem_backup ? "aviso" : "neutro"), it.desfazer));
    }));
    const corpo = h("div", lista,
      previa.reinicio ? h("p.conf-reinicio", UI.ico("reiniciar"), "Algumas alterações só terão efeito depois de reiniciar o PC.") : null);
    const botoes = [{ texto: "Cancelar", cls: "fantasma", valor: false }];
    const ok = { texto: previa.simular ? "Simular alterações" : "Confirmar e aplicar", cls: previa.altos ? "perigo" : "primario", valor: true };
    if (previa.altos) {
      entendo = UI.marcar(`Entendo os riscos (${previa.altos} item(ns) de RISCO ALTO)`, false, (v) => { btnOk.disabled = !v; }, "perigo");
      entendo.classList.add("esq");
      botoes.unshift({ texto: "", cls: "fantasma esq", valor: null });
    }
    botoes.push(ok);
    const p = UI.modal({ titulo: `Confirmar ${n} ${n === 1 ? "alteração" : "alterações"}`, icone: "escudo", largo: true,
      sub: previa.simular ? "MODO SIMULAÇÃO — nada será alterado de verdade; tudo será apenas registrado no log."
        : "Antes de aplicar será criado um ponto de restauração. O valor original de cada item é salvo no backup do app.",
      corpo, botoes, fecharFora: false });
    const pe = document.querySelector("#camada-modal .modal:last-child .modal-pe");
    const btnOk = pe.lastElementChild;
    if (entendo) { pe.firstElementChild.replaceWith(entendo); btnOk.disabled = true; }
    return (await p) === true;
  }

  /* executar(aba, mudancas, origem) → Promise<resultado do lote | null> */
  async function executar(aba, mudancas, origem, forcar = false) {
    const previa = await App.api.lote_previa(aba, mudancas);
    if (!(await confirmar(previa))) return null;
    const r = await App.api.lote_executar(aba, mudancas, origem, forcar);
    if (!r.iniciado) {
      if (r.motivo === "admin") UI.informar("Administrador necessário", "Para alterar o sistema o app precisa estar rodando como administrador. Feche e abra novamente o Otimizador (aceite o pedido do Windows).");
      return null;
    }
    return acompanhar(previa.simular ? "Simulando alterações" : "Aplicando alterações");
  }

  function acompanhar(titulo) {
    return new Promise((resolve) => {
      const barra = UI.barra("hero-barra"), txt = h("div.prog-txt", "Preparando…");
      const area = h("div", barra, txt);
      let fecharModal;
      UI.modal({ titulo: titulo + "…", icone: "otimizar", corpo: area, fecharFora: false,
        botoes: [{ texto: "Fechar", cls: "primario", acao: (fim) => fecharModal ? fim(true) : null }] });
      const modal = document.querySelector("#camada-modal .modal:last-child");
      const btnFechar = modal.querySelector(".modal-pe .btn");
      btnFechar.disabled = true;
      const offP = ouvir("lote_progresso", (e) => { barra.definir(e.n ? 100 * e.i / e.n : 100); txt.textContent = e.texto; });
      const offF = ouvir("lote_fim", (e) => {
        offP(); offF();
        barra.definir(100);
        const tit = modal.querySelector(".modal-cab h2");
        if (e.erro) { tit.lastChild.textContent = "Erro inesperado"; area.replaceChildren(h("div.aviso-caixa.perigo", UI.ico("alerta"), h("span", e.erro))); }
        else if (e.cancelado) { tit.lastChild.textContent = "Cancelado — nada foi alterado"; area.replaceChildren(); }
        else {
          tit.lastChild.textContent = `${e.simular ? "Simulação concluída" : "Concluído"}: ${e.ok} de ${e.total} com sucesso`;
          area.replaceChildren(UI.linhasResultado(e.resultados.map((x) => [x.ok, `${x.verbo}: ${x.nome}`, x.mensagem])));
          if (e.reiniciar) {
            const pe = modal.querySelector(".modal-pe");
            pe.prepend(h("span.link.esq", { style: { cursor: "default" } }, UI.ico("reiniciar"), "Reinicie para concluir"),
              h("button.btn", { onclick: reiniciar }, UI.ico("reiniciar"), "Reiniciar agora"));
          }
        }
        fecharModal = true; btnFechar.disabled = false;
        resolve(e);
      });
    });
  }

  async function reiniciar() {
    if (await UI.perguntar("Reiniciar agora?", "O PC será reiniciado em 10 segundos. Salve o que estiver aberto antes.", "Reiniciar", "Cancelar", true))
      App.api.reiniciar_pc("concluir as alterações");
  }

  function ouvir(tipo, fn) {          // App.on com "desligar"
    App.on(tipo, fn);
    return () => { const l = App.ouvintes[tipo]; const i = l.indexOf(fn); if (i >= 0) l.splice(i, 1); };
  }

  window.Lote = { executar, acompanhar, ouvir, reiniciar, RISCO };
})();
