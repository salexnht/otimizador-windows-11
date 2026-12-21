/* Núcleo da interface: navegação, menu lateral, rodapé, eventos vindos do Python e perguntas. */
(function () {
  const h = UI.h;

  const NAV = [
    { chave: "painel", rotulo: "Painel", icone: "painel" },
    { chave: "recomendacoes", rotulo: "Recomendações", icone: "recomendacoes" },
    { grupo: "hardware", rotulo: "Hardware", icone: "hardware",
      abas: [["visao", "Visão geral"], ["cpu", "Processador"], ["gpu", "Placa de vídeo"], ["ram", "Memória RAM"], ["armazenamento", "Armazenamento"], ["rede", "Rede"]] },
    { sep: true },
    { grupo: "ajustes", rotulo: "Ajustes", icone: "ajustes", abas: [["segura", "Segura"], ["agressiva", "Agressiva"]] },
    { chave: "limpeza", rotulo: "Limpeza", icone: "limpeza" },
    { chave: "programas", rotulo: "Programas", icone: "programas" },
    { chave: "reparos", rotulo: "Reparos", icone: "reparos" },
    { chave: "historico", rotulo: "Histórico", icone: "historico" },
  ];

  const App = {
    api: null, info: null, defs: {}, inst: {}, atual: null, ouvintes: {}, ultimaDoGrupo: {},

    /* Registro de páginas: def = {titulo, subtitulo, montar(el, pg), mostrar(pg), ocultar(pg)} */
    pagina(chave, def) { this.defs[chave] = def; },

    on(tipo, fn) { (this.ouvintes[tipo] ||= []).push(fn); },
    evento(e) {
      if (e.tipo === "pergunta") {
        UI.perguntar(e.titulo, e.texto, e.sim, e.nao, e.perigo).then((v) => this.api.responder(e.id, v));
        return;
      }
      for (const fn of this.ouvintes[e.tipo] || []) { try { fn(e); } catch (err) { console.error(err); } }
    },

    grupoDe(chave) { return NAV.find((n) => n.abas && n.abas.some(([k]) => k === chave)); },

    ir(chave) {
      if (chave === "otimizar" || chave === "jogos") chave = "painel";   // abas retiradas do menu (21/12/2026)
      if (!this.defs[chave]) chave = "em_breve:" + chave;
      if (chave === this.atual) return;
      const anterior = this.inst[this.atual];
      if (anterior) { anterior.el.hidden = true; anterior.def.ocultar && anterior.def.ocultar(anterior); }
      let pg = this.inst[chave];
      if (!pg) {
        const [base, alvo] = chave.split(":");
        const def = this.defs[base];
        const el = h("div.pagina");
        pg = { chave, alvo: alvo || base, def, el, acoes: h("div.cab-acoes") };
        document.getElementById("conteudo").append(el);
        this.inst[chave] = pg;
        def.montar(el, pg);
      } else {
        pg.el.hidden = false;
        pg.el.classList.remove("pagina"); void pg.el.offsetWidth; pg.el.classList.add("pagina");
      }
      this.atual = chave;
      const alvo = pg.alvo;
      const tit = typeof pg.def.titulo === "function" ? pg.def.titulo(pg) : pg.def.titulo;
      document.getElementById("titulo").textContent = tit || "";
      document.getElementById("subtitulo").textContent = (typeof pg.def.subtitulo === "function" ? pg.def.subtitulo(pg) : pg.def.subtitulo) || "";
      document.getElementById("acoes").replaceWith(Object.assign(pg.acoes, { id: "acoes" }));
      document.getElementById("conteudo").scrollTop = 0;

      const grupo = this.grupoDe(alvo);
      const abas = document.getElementById("abas-grupo");
      abas.hidden = !grupo;
      if (grupo) {
        this.ultimaDoGrupo[grupo.grupo] = alvo;
        abas.replaceChildren(...grupo.abas.map(([k, r]) => h("button" + (k === alvo ? ".ativo" : ""), { onclick: () => this.ir(k) }, r)));
      }
      for (const b of document.querySelectorAll(".nav-item")) b.classList.toggle("ativo", b.dataset.alvo === (grupo ? grupo.grupo : alvo));
      if (location.hash.slice(1) !== alvo) history.replaceState(null, "", "#" + alvo);
      pg.def.mostrar && pg.def.mostrar(pg);
    },

    montarMenu() {
      const nav = document.getElementById("nav");
      for (const n of NAV) {
        if (n.sep) { nav.append(h("div.sep")); continue; }
        const alvo = n.grupo || n.chave;
        const b = h("button.nav-item", { dataset: { alvo }, onclick: () => this.ir(n.grupo ? (this.ultimaDoGrupo[n.grupo] || n.abas[0][0]) : n.chave) },
          UI.ico(n.icone), h("span", n.rotulo));
        nav.append(b);
      }
      for (const el of document.querySelectorAll("[data-ico]")) el.innerHTML = Icone(el.dataset.ico);
    },

    contagemRecomendacoes(n) {
      const b = document.querySelector('.nav-item[data-alvo="recomendacoes"]');
      if (!b) return;
      b.querySelector(".contagem")?.remove();
      if (n) b.append(h("span.contagem", String(n)));
    },

    montarRodape() {
      const i = this.info, r = i.rodape || {}, rod = document.getElementById("rodape");
      const item = (rot, val, cls) => h("span" + (cls ? "." + cls : ""), rot, h("b", val));
      rod.append(
        item("Modo", i.simular ? "Simulação" : "Real", i.simular ? "sim" : ""),
        item("Windows", r.windows || "—"),
        r.ram_gb != null ? item("Memória", r.ram_gb + " GB") : null,
        r.nucleos != null ? item("Processador", r.nucleos + " núcleos lógicos") : null,
        r.c_livre_gb != null ? item("C:", r.c_livre_gb.toLocaleString("pt-BR") + " GB livres") : null);
      const chip = document.getElementById("admin-chip");
      chip.classList.toggle("ok", !!i.admin);
      chip.replaceChildren(h("i"), i.admin ? "Administrador" : "Sem privilégios de administrador");
      document.getElementById("versao").textContent = "Versão " + i.versao;
      document.getElementById("faixa-simulacao").hidden = !i.simular;
      document.body.classList.toggle("sim", !!i.simular);
    },

    async iniciar() {
      this.api = window.pywebview.api;
      this.info = await this.api.info();
      this.montarMenu();
      this.montarRodape();
      this.on("diagnostico", (d) => d.pronto && this.contagemRecomendacoes(d.n));
      const inicial = location.hash.slice(1) || "painel";
      this.ir(inicial);
      Analise.iniciar();
    },
  };

  window.App = App;
  addEventListener("blur", () => document.body.classList.add("sem-foco"));
  addEventListener("focus", () => document.body.classList.remove("sem-foco"));
  let iniciado = false;
  const comecar = () => { if (!iniciado && window.pywebview && window.pywebview.api && window.pywebview.api.info) { iniciado = true; App.iniciar(); } };
  window.addEventListener("pywebviewready", comecar);
  document.addEventListener("DOMContentLoaded", comecar);
})();
