/* Componentes da interface: construção de elementos, medidores, contagem animada, interruptores, janelas
   (modal), perguntas, avisos rápidos (toast). Sem bibliotecas. */
(function () {
  const UI = {};

  UI.esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  /* h("div.card.surge", {onclick, style}, filhos...) — cria elementos. Texto é sempre escapado. */
  UI.h = function (sel, attrs, ...filhos) {
    const [tag, ...classes] = sel.split(".");
    const el = document.createElement(tag || "div");
    if (classes.length) el.className = classes.join(" ");
    if (attrs && (typeof attrs !== "object" || attrs instanceof Node || Array.isArray(attrs))) { filhos.unshift(attrs); attrs = null; }
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v == null || v === false) continue;
      if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
      else if (k === "html") el.innerHTML = v;
      else if (k === "style" && typeof v === "object") Object.assign(el.style, v);
      else if (k === "dataset") Object.assign(el.dataset, v);
      else el.setAttribute(k, v === true ? "" : v);
    }
    for (const f of filhos.flat()) {
      if (f == null || f === false) continue;
      el.append(f instanceof Node ? f : document.createTextNode(String(f)));
    }
    return el;
  };
  const h = UI.h;

  UI.ico = (nome, cls) => { const s = h("span" + (cls ? "." + cls : "")); s.innerHTML = Icone(nome); s.style.display = "inline-flex"; return s; };

  /* Contagem animada de um número até "para" (formatar devolve o texto mostrado). */
  UI.contar = function (el, para, formatar = (v) => Math.round(v).toLocaleString("pt-BR"), ms = 900) {
    const de = Number(el.dataset.valor ?? 0);
    el.dataset.valor = para;
    if (de === para || matchMedia("(prefers-reduced-motion: reduce)").matches) { el.textContent = formatar(para); return; }
    const t0 = performance.now();
    cancelAnimationFrame(el._raf);
    const passo = (t) => {
      const k = Math.min(1, (t - t0) / ms), e = 1 - Math.pow(1 - k, 3);
      el.textContent = formatar(de + (para - de) * e);
      if (k < 1) el._raf = requestAnimationFrame(passo);
    };
    el._raf = requestAnimationFrame(passo);
  };

  /* Medidor circular com degradê. m.definir(pct) anima o preenchimento. */
  let gradId = 0;
  UI.medidor = function (tam = 86, esp = 8, cores = ["#4C8DFF", "#A855F7"]) {
    const id = "g" + (++gradId), r = (tam - esp) / 2, c = 2 * Math.PI * r;
    const el = h("div.medidor", { style: { width: tam + "px", height: tam + "px" } });
    el.innerHTML = `<svg width="${tam}" height="${tam}"><defs><linearGradient id="${id}" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="${cores[0]}"/><stop offset="1" stop-color="${cores[1]}"/></linearGradient></defs>
      <circle class="trilho" cx="${tam / 2}" cy="${tam / 2}" r="${r}" fill="none" stroke-width="${esp}"/>
      <circle class="valor" cx="${tam / 2}" cy="${tam / 2}" r="${r}" fill="none" stroke="url(#${id})" stroke-width="${esp}"
        stroke-linecap="round" stroke-dasharray="${c}" stroke-dashoffset="${c}"/></svg>`;
    const centro = h("div.centro");
    el.append(centro);
    const arco = el.querySelector(".valor");
    el.centro = centro;
    el.definir = (pct) => { requestAnimationFrame(() => { arco.style.strokeDashoffset = c * (1 - Math.max(0, Math.min(100, pct)) / 100); }); };
    return el;
  };

  UI.barra = function (cls = "") {
    const i = h("i"), el = h("div.barra" + (cls ? "." + cls : ""), i);
    el.definir = (pct) => requestAnimationFrame(() => { i.style.width = Math.max(0, Math.min(100, pct)) + "%"; });
    return el;
  };

  UI.interruptor = function (ligado, aoMudar, desligado = false) {
    const inp = h("input", { type: "checkbox" });
    inp.checked = !!ligado; inp.disabled = !!desligado;
    if (aoMudar) inp.addEventListener("change", () => aoMudar(inp.checked));
    const el = h("label.interruptor", inp, h("i"));
    el.input = inp;
    return el;
  };

  UI.marcar = function (texto, marcado, aoMudar, cls = "") {
    const inp = h("input", { type: "checkbox" });
    inp.checked = !!marcado;
    if (aoMudar) inp.addEventListener("change", () => aoMudar(inp.checked));
    const el = h("label.marcar" + (cls ? "." + cls : ""), inp, texto != null ? h("span", texto) : null);
    el.input = inp;
    return el;
  };

  UI.selo = (texto, tipo = "neutro") => h("span.selo." + tipo, texto);

  /* ------------------------------------------------------------------ janelas */
  UI.modal = function ({ titulo, icone, sub, corpo, botoes = [], largo = false, fecharFora = true, esc = fecharFora }) {
    return new Promise((resolve) => {
      const camada = document.getElementById("camada-modal");
      const fim = (v) => { fundo.remove(); document.removeEventListener("keydown", tecla); resolve(v); };
      const tecla = (e) => { if (esc && e.key === "Escape") fim(null); };
      const pe = h("div.modal-pe");
      for (const b of botoes) {
        const el = h("button.btn" + (b.cls ? "." + b.cls.split(" ").join(".") : ""), { onclick: () => (b.acao ? b.acao(fim) : fim(b.valor)) },
          b.icone ? UI.ico(b.icone) : null, b.texto);
        pe.append(el);
      }
      const corpoEl = h("div.modal-corpo");
      if (typeof corpo === "string") corpoEl.textContent = corpo; else if (corpo) corpoEl.append(corpo);
      const modal = h("div.modal" + (largo ? ".largo" : ""),
        h("div.modal-cab", h("h2", icone ? UI.ico(icone) : null, titulo), sub ? h("p", sub) : null),
        corpoEl, botoes.length ? pe : null);
      const fundo = h("div.fundo-modal", modal);
      if (fecharFora) fundo.addEventListener("mousedown", (e) => { if (e.target === fundo) fim(null); });
      document.addEventListener("keydown", tecla);
      camada.append(fundo);
      modal.fechar = fim;
    });
  };

  UI.perguntar = (titulo, texto, sim = "Sim", nao = "Cancelar", perigo = false) =>
    UI.modal({ titulo, icone: perigo ? "alerta" : "info", corpo: texto, fecharFora: false, esc: true,
      botoes: [{ texto: nao, valor: false, cls: "fantasma" }, { texto: sim, valor: true, cls: perigo ? "perigo" : "primario" }] })
      .then((v) => v === true);

  UI.informar = (titulo, texto) => UI.modal({ titulo, icone: "info", corpo: texto, botoes: [{ texto: "Ok", valor: true, cls: "primario" }] });

  /* Lista de resultados (ok / falhou) numa janela. linhas = [[ok, nome, detalhe], ...] */
  UI.linhasResultado = function (linhas) {
    return h("div.linhas-res", linhas.map(([ok, nome, det], i) =>
      h("div.linha-res.surge", { style: { "--i": Math.min(i, 12) } },
        h("span.i." + (ok ? "ok" : "erro"), { html: Icone(ok ? "check" : "x") }),
        h("div", h("b", nome), det ? h("small", det) : null))));
  };

  UI.toast = function (texto, icone = "check") {
    const el = h("div.toast", UI.ico(icone), h("span", texto));
    document.getElementById("toasts").append(el);
    setTimeout(() => { el.classList.add("sai"); setTimeout(() => el.remove(), 400); }, 3200);
  };

  UI.carregando = (texto = "Carregando…") => h("div.carregando", h("span.giro"), texto);

  window.UI = UI;
})();
