/* Telas que ainda não foram refeitas na interface nova: avisa e mostra como abrir a clássica. */
(function () {
  const h = UI.h;
  const NOMES = { otimizar: "Otimizar", jogos: "Jogos", recomendacoes: "Recomendações", visao: "Hardware", cpu: "Processador",
    gpu: "Placa de vídeo", ram: "Memória RAM", armazenamento: "Armazenamento", rede: "Rede", segura: "Ajustes", agressiva: "Ajustes",
    limpeza: "Limpeza", reparos: "Reparos", historico: "Histórico" };
  App.pagina("em_breve", {
    titulo: (pg) => NOMES[pg.alvo] || pg.alvo,
    subtitulo: "Esta tela ainda está sendo refeita na interface nova.",
    montar(el) {
      el.append(h("div.card.surge", { style: { padding: "34px", display: "flex", gap: "18px", alignItems: "center" } },
        h("div.chip-ico", { html: Icone("relogio") }),
        h("div", h("b", "Em construção na interface nova"),
          h("p", { style: { margin: "4px 0 0", color: "var(--txt-2)" } },
            "Tudo desta tela continua funcionando na interface clássica (abra o Otimizador sem a opção --web)."))));
    },
  });
})();
