/* Foguete neon do Painel.
   Repouso: só animações CSS de transform/opacity em camadas HTML (a placa de vídeo compõe; sem redesenho).
   Otimizando: canvas com partículas de propulsão e rastros de velocidade (requestAnimationFrame), mais forte
   conforme o progresso. Fim: decola, explosão de energia e volta pousando. O canvas para sozinho fora disso
   e quando a janela fica escondida (o navegador pausa o requestAnimationFrame). */
(function () {
  const ANG = 35 * Math.PI / 180;                 // inclinação do foguete (aponta para cima e à direita)
  const DIR_RASTRO = [-Math.sin(ANG), Math.cos(ANG)];   // de onde sai a propulsão (para baixo-esquerda)

  const SVG_CORPO = `
  <svg class="corpo" viewBox="0 0 120 200" fill="none" stroke-linecap="round" stroke-linejoin="round">
    <defs>
      <linearGradient id="fg-corpo" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#7FF3FF"/><stop offset="1" stop-color="#38C8FF"/></linearGradient>
      <radialGradient id="fg-janela" cx=".4" cy=".35" r=".8"><stop offset="0" stop-color="#C9FBFF" stop-opacity=".55"/><stop offset="1" stop-color="#38E1FF" stop-opacity="0"/></radialGradient>
    </defs>
    <g stroke="url(#fg-corpo)" stroke-width="3.4">
      <path d="M60 12 C83 34 89 74 84 120 L36 120 C31 74 37 34 60 12 Z" fill="rgba(56,225,255,.05)"/>
      <path d="M45 40 Q60 33 75 40"/>
      <circle cx="60" cy="68" r="14" fill="url(#fg-janela)"/>
      <circle cx="60" cy="68" r="8.5"/>
      <rect x="54.5" y="90" width="11" height="24" rx="5.5" fill="rgba(56,225,255,.18)"/>
      <path d="M38 94 L18 122 L21 142 L38 127"/>
      <path d="M82 94 L102 122 L99 142 L82 127"/>
      <path d="M46 120 L50 130 L70 130 L74 120"/>
    </g>
  </svg>`;
  const SVG_CHAMA = `
  <svg viewBox="0 0 60 90" fill="none">
    <defs>
      <linearGradient id="fg-chama" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#E9FDFF"/><stop offset=".35" stop-color="#38E1FF"/><stop offset="1" stop-color="#E046F5" stop-opacity="0"/></linearGradient>
      <linearGradient id="fg-chama-in" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff"/><stop offset="1" stop-color="#7FF3FF" stop-opacity="0"/></linearGradient>
    </defs>
    <path d="M12 2 Q30 92 48 2 Q30 14 12 2 Z" fill="url(#fg-chama)"/>
    <path d="M21 2 Q30 52 39 2 Q30 9 21 2 Z" fill="url(#fg-chama-in)"/>
  </svg>`;
  const SVG_RASTRO = `
  <svg viewBox="0 0 80 120" fill="none" stroke-linecap="round" stroke-width="3.2">
    <path d="M22 6 L14 70" stroke="#E046F5"/><path d="M40 10 L36 110" stroke="#C04DF5"/>
    <path d="M58 6 L64 82" stroke="#E046F5"/><path d="M31 40 L27 64" stroke="#8B5CF6"/>
  </svg>`;

  function criar(alvo) {
    const h = UI.h;
    const palco = h("div.palco");
    palco.innerHTML = `
      <i class="estrelas e1"></i><i class="estrelas e2"></i>
      <canvas class="fx"></canvas>
      <i class="onda"></i>
      <div class="flutua"><div class="nave">
        <div class="rastro">${SVG_RASTRO}</div>
        <div class="chama-escala"><div class="chama">${SVG_CHAMA}</div></div>
        ${SVG_CORPO}
      </div></div>
      <i class="chao"></i><i class="reflexo"></i>
      <div class="selo-ok">${Icone("check")}</div>`;
    alvo.append(palco);

    const cv = palco.querySelector("canvas"), ctx = cv.getContext("2d");
    const nave = palco.querySelector(".flutua"), escala = palco.querySelector(".chama-escala");
    let raf = 0, parts = [], riscos = [], forca = 0, alvoForca = 0, ultimo = 0, emitindo = false, estrelasNovas = 0;

    function medir() {
      const r = palco.getBoundingClientRect(), dpr = Math.min(2, devicePixelRatio || 1);
      cv.width = Math.round(r.width * dpr); cv.height = Math.round(r.height * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      return r;
    }
    function bocal() {        // posição da saída da propulsão no palco
      const p = palco.getBoundingClientRect(), n = nave.getBoundingClientRect();
      const cx = n.left - p.left + n.width / 2, cy = n.top - p.top + n.height / 2;
      const d = n.height * 0.26;
      return [cx + DIR_RASTRO[0] * d, cy + DIR_RASTRO[1] * d];
    }

    function quadro(t) {
      const dt = Math.min(0.05, (t - (ultimo || t)) / 1000); ultimo = t;
      forca += (alvoForca - forca) * Math.min(1, dt * 3);
      const W = cv.width / (ctx.getTransform().a || 1), H = cv.height / (ctx.getTransform().d || 1);
      ctx.clearRect(0, 0, W, H);
      ctx.globalCompositeOperation = "lighter";

      // rastros de velocidade (estrelas passando)
      const taxaRiscos = emitindo ? 10 + 70 * forca : 0;
      estrelasNovas += taxaRiscos * dt;
      while (estrelasNovas >= 1) {
        estrelasNovas -= 1;
        riscos.push({ x: Math.random() * (W + 200) - 50, y: -40 - Math.random() * 80, v: 500 + Math.random() * 600 * (0.5 + forca), c: Math.random() < 0.5 ? "56,225,255" : "180,140,255" });
      }
      for (let i = riscos.length - 1; i >= 0; i--) {
        const s = riscos[i];
        s.x += DIR_RASTRO[0] * s.v * dt; s.y += DIR_RASTRO[1] * s.v * dt;
        if (s.y > H + 60 || s.x < -80) { riscos.splice(i, 1); continue; }
        const L = 18 + 40 * forca;
        const g = ctx.createLinearGradient(s.x, s.y, s.x - DIR_RASTRO[0] * L, s.y - DIR_RASTRO[1] * L);
        g.addColorStop(0, `rgba(${s.c},.55)`); g.addColorStop(1, `rgba(${s.c},0)`);
        ctx.strokeStyle = g; ctx.lineWidth = 1.4;
        ctx.beginPath(); ctx.moveTo(s.x, s.y); ctx.lineTo(s.x - DIR_RASTRO[0] * L, s.y - DIR_RASTRO[1] * L); ctx.stroke();
      }

      // partículas de propulsão
      if (emitindo) {
        const [bx, by] = bocal();
        const n = Math.round((40 + 160 * forca) * dt * 4);
        for (let i = 0; i < n; i++) {
          const ab = (Math.random() - 0.5) * (0.5 - 0.2 * forca), v = 140 + Math.random() * (220 + 380 * forca);
          const dx = DIR_RASTRO[0] * Math.cos(ab) - DIR_RASTRO[1] * Math.sin(ab), dy = DIR_RASTRO[0] * Math.sin(ab) + DIR_RASTRO[1] * Math.cos(ab);
          parts.push({ x: bx, y: by, vx: dx * v, vy: dy * v, vida: 0, max: 0.35 + Math.random() * 0.5, r: 1 + Math.random() * 2.6, m: Math.random() < 0.35 });
        }
      }
      for (let i = parts.length - 1; i >= 0; i--) {
        const p = parts[i];
        p.vida += dt;
        if (p.vida >= p.max) { parts.splice(i, 1); continue; }
        p.x += p.vx * dt; p.y += p.vy * dt; p.vx *= 0.985; p.vy *= 0.985;
        const k = 1 - p.vida / p.max;
        ctx.fillStyle = p.m ? `rgba(224,70,245,${0.75 * k})` : `rgba(${120 + 135 * k | 0},235,255,${0.9 * k})`;
        ctx.beginPath(); ctx.arc(p.x, p.y, p.r * (0.6 + k), 0, 6.283); ctx.fill();
      }
      ctx.globalCompositeOperation = "source-over";
      if (emitindo || parts.length || riscos.length) raf = requestAnimationFrame(quadro);
      else { raf = 0; ultimo = 0; ctx.clearRect(0, 0, W, H); }
    }
    function ligarCanvas() { if (!raf) { medir(); raf = requestAnimationFrame(quadro); } }

    function explosao() {
      const [bx, by] = bocal();
      const r = nave.getBoundingClientRect(), p = palco.getBoundingClientRect();
      const cx = r.left - p.left + r.width / 2, cy = r.top - p.top + r.height / 2;
      for (let i = 0; i < 140; i++) {
        const a = Math.random() * 6.283, v = 80 + Math.random() * 380;
        parts.push({ x: cx, y: cy, vx: Math.cos(a) * v, vy: Math.sin(a) * v, vida: 0, max: 0.5 + Math.random() * 0.8, r: 1 + Math.random() * 2.4, m: Math.random() < 0.4 });
      }
      void bx; void by;
      ligarCanvas();
    }

    const api = {
      el: palco,
      repouso() {
        emitindo = false; alvoForca = 0;
        palco.classList.remove("acelerando", "decolando", "voltando", "sucesso", "falha");
        escala.style.transform = "";
      },
      acelerar(pct, fase) {          // pct 0..100
        if (!palco.classList.contains("acelerando")) {
          palco.classList.remove("sucesso", "falha", "decolando", "voltando");
          palco.classList.add("acelerando");
          emitindo = true; ligarCanvas();
        }
        alvoForca = Math.max(0.15, Math.min(1, pct / 100)) * (fase === "otimizar" ? 1 : 0.75);
        escala.style.transform = `scale(${1 + alvoForca * 0.55}, ${1.15 + alvoForca * 1.6})`;
      },
      sucesso() {
        return new Promise((ok) => {
          alvoForca = 1; escala.style.transform = "scale(1.6, 2.9)";
          palco.classList.add("decolando");
          setTimeout(() => {
            emitindo = false; explosao();
            palco.classList.remove("acelerando", "decolando");
            palco.classList.add("voltando", "sucesso");
            escala.style.transform = "";
            setTimeout(() => { palco.classList.remove("voltando"); ok(); }, 1100);
          }, 850);
        });
      },
      falha() {
        emitindo = false; alvoForca = 0; escala.style.transform = "";
        palco.classList.remove("acelerando", "decolando");
        palco.classList.add("falha");
      },
      destruir() { emitindo = false; cancelAnimationFrame(raf); raf = 0; },
    };
    new ResizeObserver(() => { if (raf) medir(); }).observe(palco);
    return api;
  }

  window.Foguete = { criar };
})();
