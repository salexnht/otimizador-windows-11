/* Botão "Procurar atualização" (barra lateral, ao lado da versão). Só consulta o GitHub quando clicado.
   Versão nova: baixa o instalador da release, confere e abre; o instalador fecha o app, atualiza e abre de novo. */
(function () {
  const h = UI.h;

  const tamanho = (b) => (b ? (b / 1024 / 1024).toLocaleString("pt-BR", { maximumFractionDigits: 1 }) + " MB" : "");

  async function procurar(btn) {
    btn.disabled = true;
    const rot = btn.lastChild.textContent;
    btn.lastChild.textContent = "Procurando…";
    let r;
    try { r = await App.api.atualizacao_verificar(); } finally { btn.disabled = false; btn.lastChild.textContent = rot; }
    if (r.erro) return UI.informar("Não foi possível procurar", r.erro);
    if (!r.nova) return UI.informar("Você está na versão mais nova", `Esta é a versão ${r.atual}. A mais nova no GitHub é a ${r.versao || r.atual}.`);
    marcarNova(btn, r.versao);
    return oferecer(r);
  }

  async function oferecer(r) {
    const quando = r.publicada ? new Date(r.publicada).toLocaleDateString("pt-BR") : null;
    const corpo = h("div.at-corpo",
      h("div.an-grade",
        h("div.an-item", h("small", "Você tem"), h("b", "Versão " + r.atual)),
        h("div.an-item.ok", h("small", "Disponível"), h("b", "Versão " + r.versao + (quando ? " · " + quando : ""))),
        r.arquivo ? h("div.an-item", h("small", "Download"), h("b", tamanho(r.arquivo.tamanho) || "—")) : null),
      r.notas ? h("div.at-notas", r.notas) : null,
      h("p.an-nota", !r.instalado
        ? "Esta cópia não está instalada (portátil). Abra a página e baixe a versão nova à mão."
        : r.simular ? "Modo simulação: nada é baixado nem instalado."
          : "O Otimizador fecha, a versão nova é instalada por cima (histórico e backups ficam) e ele abre de novo sozinho."));
    const acao = !r.instalado || !r.arquivo ? "pagina" : "instalar";
    const ok = await UI.modal({ titulo: "Atualização disponível", icone: "seta_baixo", largo: true, corpo, fecharFora: false, esc: true,
      botoes: [{ texto: "Agora não", cls: "fantasma", valor: false },
        { texto: acao === "pagina" ? "Abrir página de download" : "Atualizar agora", cls: "primario", valor: true }] });
    if (!ok) return;
    if (acao === "pagina") return App.api.atualizacao_pagina();
    return instalar();
  }

  async function instalar() {
    const r = await App.api.atualizacao_instalar();
    if (!r.iniciado) {
      if (r.motivo === "simulacao") return UI.informar("Simulação", "No modo simulação a atualização não é baixada nem instalada.");
      if (r.motivo === "portatil" || r.motivo === "sem_instalador") return App.api.atualizacao_pagina();
      if (r.motivo === "ocupado") return UI.informar("Espere terminar", "Há uma otimização em andamento. Atualize quando ela terminar.");
      return UI.informar("Nada para atualizar", "Procure a atualização de novo.");
    }
    const barra = UI.barra();
    const txt = h("p.an-nota", "Baixando a versão nova do GitHub…");
    let fechar = () => {};
    UI.modal({ titulo: "Atualizando…", icone: "seta_baixo", corpo: h("div", barra, txt), fecharFora: false, esc: false,
      botoes: [{ texto: "Fechar", cls: "fantasma", acao: (f) => fechar(f) }] });
    const pe = document.querySelector(".fundo-modal:last-child .modal-pe");
    if (pe) pe.hidden = true;
    const ouvirProg = (e) => { barra.definir(e.pct); if (e.texto) txt.textContent = e.texto; else txt.textContent = `Baixando a versão nova do GitHub… ${Math.round(e.pct)}%`; };
    const ouvirFim = (e) => {
      App.ouvintes.atualizacao_progresso = (App.ouvintes.atualizacao_progresso || []).filter((f) => f !== ouvirProg);
      App.ouvintes.atualizacao_fim = (App.ouvintes.atualizacao_fim || []).filter((f) => f !== ouvirFim);
      if (e.ok) { barra.definir(100); txt.textContent = "Instalador aberto. O Otimizador vai fechar e abrir de novo já atualizado."; return; }
      txt.textContent = "Não deu certo: " + e.erro;
      txt.classList.add("aviso");
      fechar = (f) => f(null);
      if (pe) pe.hidden = false;
    };
    App.on("atualizacao_progresso", ouvirProg);
    App.on("atualizacao_fim", ouvirFim);
  }

  function marcarNova(btn, versao) {
    btn.classList.add("nova");
    btn.title = `Versão ${versao} disponível`;
  }

  function montar() {
    const versao = document.getElementById("versao");
    if (!versao || document.getElementById("btn-atualizar")) return;
    const btn = h("button.at-btn", { id: "btn-atualizar", title: "Procurar uma versão nova no GitHub", onclick: () => procurar(btn) },
      UI.ico("seta_baixo"), h("span", "Procurar atualização"));
    versao.after(btn);
  }

  window.Atualizar = { montar, procurar };
  montar();
})();
