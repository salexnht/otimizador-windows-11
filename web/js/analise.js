/* Análise do PC (Hardware Analyzer): janela "Analisando este PC", indicador na barra lateral, cartão com
   o resultado e o botão "Analisar de novo". O analisador só LÊ o Windows. Roda sozinho uma vez, na
   primeira vez que o otimizador abre neste PC (ou quando o processador, a placa-mãe ou a RAM mudam). */
(function () {
  const h = UI.h;
  const LIDOS = ["Processador", "Placa de vídeo", "Memória RAM", "Placa-mãe e BIOS", "Discos", "Energia e bateria",
    "Periféricos do caixa (leitor, impressora, SAT, TEF)", "Programas de trabalho e acesso remoto"];

  const A = {
    estado: null, ouvintes: [], timer: 0, janelaAberta: false, mostrouResultado: false,

    ouvir(fn) { this.ouvintes.push(fn); if (this.estado) fn(this.estado); },

    async atualizar() {
      let e;
      try { e = await App.api.analise_estado(); } catch (_) { return this.estado; }
      const estava = this.estado && this.estado.rodando;
      this.estado = e;
      for (const fn of this.ouvintes) { try { fn(e); } catch (err) { console.error(err); } }
      clearTimeout(this.timer);
      if (e.rodando) this.timer = setTimeout(() => this.atualizar(), 1000);
      return e;
    },

    /* Na abertura do app: se a análise está rodando (1ª vez neste PC), abre a janela. */
    async iniciar() {
      montarChip();
      const e = await this.atualizar();
      if (e && e.rodando) this.abrir();
      else if (e && e.resultado && !this.mostrouResultado) this.abrir();   // terminou antes da tela abrir
    },

    /* Os botões de otimizar chamam antes de começar: se está analisando, mostra a janela e espera. */
    async esperar() {
      const e = await this.atualizar();
      if (!e || !e.rodando) return;
      await this.abrir(true);      // volta quando a análise terminou e a pessoa clicou em "Continuar para otimizar"
    },

    async refazer() {
      const ok = await UI.perguntar("Analisar este PC de novo?",
        "Use quando trocar uma peça (processador, placa-mãe, memória, disco, placa de vídeo) ou instalar um periférico do caixa. " +
        "O analisador só lê o PC, não muda nada. Leva de 10 a 30 segundos.", "Analisar agora", "Cancelar");
      if (!ok) return;
      const r = await App.api.analise_refazer();
      if (!r.iniciado) return UI.informar("Não foi possível analisar",
        r.motivo === "sem_analisador" ? "O Hardware Analyzer não foi encontrado junto do Otimizador." : "A análise está desligada neste modo.");
      this.mostrouResultado = false;
      await this.atualizar();
      this.abrir();
    },

    /* "Tipo deste PC": se a análise errou, a pessoa marca em qual perfil o PC se encaixa. */
    async escolherTipo() {
      const e = (await this.atualizar()) || {};
      if (e.rodando) return UI.informar("Análise em andamento", "Espere a análise deste PC terminar e tente de novo.");
      const m = e.manual || {};
      let tipo = m.tipo || "", caixa = m.caixa === true ? "sim" : m.caixa === false ? "nao" : "";
      const detectado = e.tipo_manual ? e.aparelho_detectado : e.aparelho;
      const grupo = (titulo, ajuda, opcoes, atual, ao) => {
        const botoes = opcoes.map(([v, rot, sub]) => {
          const b = h("button.an-opcao", { type: "button", onclick: () => { ao(v); botoes.forEach((x) => x.classList.toggle("sel", x === b)); } },
            h("b", rot), sub ? h("small", sub) : null);
          if (v === atual) b.classList.add("sel");
          return b;
        });
        return h("div.an-escolha", h("h4", titulo), h("p.an-nota", ajuda), h("div.an-opcoes", botoes));
      };
      const corpo = h("div",
        grupo("Que tipo de computador é este?",
          "Muda as regras de energia e o perfil dos ajustes. Se este PC tiver bateria, os cuidados com a bateria continuam valendo.",
          [["", "Automático", detectado ? "Detectado: " + detectado : "o analisador decide"],
           ["desktop", "Desktop", "PC de mesa, gabinete"], ["notebook", "Notebook", "ou tablet com teclado"],
           ["mini_pc", "Mini PC", "NUC, PC compacto"], ["all_in_one", "All-in-one", "tela e PC juntos"],
           ["workstation", "Workstation", "PC profissional"]], tipo, (v) => (tipo = v)),
        grupo("Este PC é usado como caixa (PDV)?",
          "Caixa liga proteções extras: não suspende, não desliga o disco, mantém o relógio e a impressora. " +
          "Periféricos plugados (leitor, impressora) continuam protegidos mesmo marcando \"Não\".",
          [["", "Automático", e.modo_pdv && !e.caixa_manual ? "Detectado: é caixa" : "o analisador decide"],
           ["sim", "Sim, é caixa", "loja, mercado, PDV"], ["nao", "Não é caixa", "uso pessoal ou escritório"]],
          caixa, (v) => (caixa = v)));
      const ok = await UI.modal({ titulo: "Tipo deste PC", icone: "hardware", largo: true, corpo, fecharFora: false, esc: true,
        sub: "Se a análise errou, marque aqui em qual perfil este PC se encaixa. Vale mais que a detecção.",
        botoes: [{ texto: "Cancelar", cls: "fantasma", valor: false }, { texto: "Salvar e analisar", cls: "primario", valor: true }] });
      if (!ok) return;
      const r = await App.api.analise_tipo_salvar(tipo || null, caixa || null);
      if (!r.ok) return UI.informar("Não foi possível salvar",
        r.motivo === "rodando" ? "A análise deste PC está em andamento. Espere terminar e tente de novo."
          : r.motivo === "sem_analisador" ? "O Hardware Analyzer não foi encontrado junto do Otimizador."
            : "Não consegui gravar a configuração do analisador.");
      this.mostrouResultado = false;
      await this.atualizar();
      this.abrir();
    },

    abrir(paraOtimizar = false) {
      if (this.janelaAberta) return this.janelaPromessa;
      this.janelaAberta = true;
      let resolver;
      this.janelaPromessa = new Promise((r) => (resolver = r));
      const corpo = h("div.an-corpo");
      let fechar = () => {};
      const btn = h("button.btn", { onclick: () => fechar() }, "Continuar em segundo plano");
      const pinta = (e) => {
        if (!this.janelaAberta) return;
        if (e.rodando) {
          btn.textContent = paraOtimizar ? "Esperando a análise…" : "Continuar em segundo plano";
          btn.disabled = paraOtimizar;
          corpo.replaceChildren(telaAnalisando(e, paraOtimizar));
        } else {
          btn.textContent = paraOtimizar ? "Continuar para otimizar" : "Pronto";
          btn.disabled = false; btn.classList.add("primario");
          corpo.replaceChildren(telaResultado(e));
          this.mostrouResultado = true;
        }
      };
      this.ouvir(pinta);
      UI.modal({ titulo: "Análise deste PC", icone: "hardware", largo: true, corpo, fecharFora: false, esc: false, botoes: [] });
      const modal = corpo.closest(".modal");
      modal.classList.add("an-modal");
      modal.append(h("div.modal-pe", btn));
      fechar = () => { this.janelaAberta = false; this.ouvintes = this.ouvintes.filter((f) => f !== pinta); modal.fechar(null); resolver(); };
      return this.janelaPromessa;
    },
  };

  /* ------------------------------------------------------------------ telas da janela */
  function telaAnalisando(e, paraOtimizar) {
    const primeira = !e.motivo || /primeira/.test(e.motivo);
    return h("div",
      h("div.an-topo",
        h("div.an-radar", h("i"), h("i"), h("span", { html: Icone("hardware") })),
        h("div",
          h("h3", primeira ? "Conhecendo este PC…" : "Analisando este PC de novo…"),
          h("p.an-tempo", `${e.segundos || 0} s`),
          h("small", primeira ? "Isso acontece só na primeira vez neste PC." : `Motivo: ${e.motivo}.`))),
      UI.barraInfinita(),
      h("div.an-lidos", LIDOS.map((t, i) => h("span.an-lido", { style: { "--i": i } }, t))),
      h("p.an-nota", "O analisador só LÊ o computador: não muda nenhuma configuração do Windows. ",
        paraOtimizar ? "A otimização começa assim que ele terminar, já sabendo o que não pode ser mexido neste PC."
          : "Os botões de otimizar esperam ele terminar para saber o que não pode ser mexido neste PC."));
  }

  function telaResultado(e) {
    if (!e.disponivel) {
      return h("div", h("div.an-topo", h("div.chip-ico", { html: Icone("alerta") }),
        h("div", h("h3", "Não foi possível analisar este PC"),
          h("small", "O otimizador continua funcionando como antes: os botões aplicam só os ajustes da Otimização Segura."))));
    }
    const chip = (rot, val, cls) => h("div.an-item" + (cls ? "." + cls : ""), h("small", rot), h("b", val || "—"));
    const prot = e.protegidos || [];
    return h("div",
      h("div.an-topo", h("div.chip-ico.ok", { html: Icone("check") }),
        h("div", h("h3", "PC analisado"), h("small", "Pronto. Agora é só otimizar. Não analiso de novo, a não ser que você troque uma peça."))),
      h("div.an-grade",
        chip("Tipo de aparelho", e.aparelho + (e.confianca ? ` (${e.confianca})` : "")),
        chip("Desempenho", e.classe),
        chip("Perfil", e.perfil),
        chip("Máquina de caixa", textoCaixa(e, true), e.modo_pdv ? "aviso" : "")),
      h("p.an-nota", "Errou o tipo do PC? Use \"Tipo deste PC\" na aba Hardware para marcar o certo."),
      prot.length ? h("div.an-bloco", h("b", `Nunca serão fechados (${prot.length})`),
        h("ul", prot.slice(0, 8).map((p) => h("li", h("b", p.nome), p.motivo ? " — " + p.motivo : "")))) : null,
      e.servicos_protegidos ? h("p.an-nota", `${e.servicos_protegidos} serviço(s) do Windows ficam protegidos (não podem ser desativados).`) : null,
      (e.gargalos || []).length ? h("p.an-nota.aviso", "Gargalo principal: " + e.gargalos[0]) : null);
  }

  function textoCaixa(e, longo) {
    if (e.caixa_manual) return e.modo_pdv ? "Sim (marcado por você)" : "Não (marcado por você)";
    if (e.modo_pdv) return longo ? "Sim — modo caixa ligado" : "Sim";
    return "Não detectada";
  }

  /* ------------------------------------------------------------------ barra lateral */
  function montarChip() {
    const pe = document.querySelector(".lateral-pe");
    if (!pe || document.getElementById("analise-chip")) return;
    const chip = h("button.analise-chip", { id: "analise-chip", hidden: true, onclick: () => (A.estado && A.estado.rodando ? A.abrir() : App.ir("visao")) });
    pe.prepend(chip);
    A.ouvir((e) => {
      chip.hidden = !e.encontrado && !e.disponivel;
      chip.classList.toggle("rodando", !!e.rodando);
      chip.classList.toggle("ok", !e.rodando && !!e.disponivel);
      chip.replaceChildren(e.rodando ? h("span.giro") : h("i"),
        e.rodando ? `Analisando o PC… ${e.segundos || 0} s` : e.disponivel ? "PC analisado" : "PC ainda não analisado");
    });
  }

  /* ------------------------------------------------------------------ cartão (aba Hardware) */
  A.cartao = function () {
    const cont = h("div.an-cartao-corpo");
    const btn = h("button.btn", { onclick: () => A.refazer() }, UI.ico("reiniciar"), "Analisar de novo");
    const btnProt = h("button.btn", { onclick: () => Protegidos.abrir() }, UI.ico("escudo"), "Proteger um programa");
    const btnTipo = h("button.btn", { onclick: () => A.escolherTipo() }, UI.ico("engrenagem"), "Tipo deste PC");
    const card = h("div.card.bloco.surge.an-cartao",
      h("div.bloco-cab", h("div.chip-ico", { html: Icone("hardware") }), h("h3", "Análise deste PC"), h("div.an-cartao-acao", btnTipo, btnProt, btn)), cont);
    A.ouvir((e) => {
      btn.disabled = !!e.rodando || (!e.encontrado && !e.disponivel);
      btnTipo.disabled = btn.disabled;
      if (e.rodando) { cont.replaceChildren(UI.carregando(`Analisando… ${e.segundos || 0} s`)); return; }
      if (!e.disponivel) {
        cont.replaceChildren(h("p.an-nota", e.encontrado ? "Este PC ainda não foi analisado. Clique em \"Analisar de novo\"."
          : "O Hardware Analyzer não está junto do Otimizador; os botões aplicam só a Otimização Segura."));
        return;
      }
      const quando = e.gerado_em ? new Date(e.gerado_em).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" }) : "—";
      const it = (rot, val) => h("div.an-item", h("small", rot), h("b", val || "—"));
      cont.replaceChildren(h("div.an-grade",
        it("Tipo de aparelho", e.aparelho + (e.tipo_manual ? " (marcado por você)" : "")),
        it("Desempenho", e.classe), it("Perfil", e.perfil),
        it("Máquina de caixa", textoCaixa(e, false)),
        it("Programas protegidos", String((e.protegidos || []).length)), it("Analisado em", quando)),
        h("p.an-nota", "Analisa sozinho só na primeira vez. Trocou uma peça? Clique em \"Analisar de novo\"."));
    });
    return card;
  };

  UI.barraInfinita = () => h("div.barra-infinita", h("i"));
  window.Analise = A;
})();
