"""Botão "Otimizar ao máximo (seguro)" — escolhido pelo usuário em 14/12/2026:
  • TODOS os ajustes da aba Otimização Segura que ainda não estão aplicados (ponto de restauração +
    histórico: tudo desfazível pelo Histórico, como na aba);
  • limpeza dos temporários (do usuário e do Windows, só arquivos com mais de 24 h; sem desfazer).
Não mexe na inicialização, na aba Agressiva, nos caches de shader nem no DISM.

Com o Hardware Analyzer presente, só entram os ajustes que ele marca como "pode_aplicar" para ESTE PC
(os outros ficam em `fora_pelo_analisador`, com o motivo). Os ajustes marcados `so_com_analisador`
(ex.: energia de máquina de caixa) só entram quando o analisador os recomenda; sem ele, ficam de fora.

Nada roda sozinho: só quando você clica e confirma. Sem custo em repouso.
"""

from dataclasses import dataclass, field

from core import aplicador, catalogo, contexto, hardware_analyzer, limpeza, logger
from core.admin import eh_admin

ALVOS_LIMPEZA = ("temp_usuario", "temp_windows")


@dataclass
class Plano:
    pendentes: list = field(default_factory=list)        # tweaks a aplicar
    ja_aplicados: list = field(default_factory=list)
    indisponiveis: list = field(default_factory=list)    # [(tweak, motivo)]
    limpeza: list = field(default_factory=list)          # [(Alvo, Medicao)]
    avisos: list = field(default_factory=list)
    fora_pelo_analisador: list = field(default_factory=list)   # [(tweak, decisão do Hardware Analyzer)]

    @property
    def limpeza_bytes(self) -> int:
        return sum(m.bytes_total for _a, m in self.limpeza)

    @property
    def limpeza_arquivos(self) -> int:
        return sum(m.n for _a, m in self.limpeza)

    @property
    def vazio(self) -> bool:
        return not self.pendentes and not self.limpeza_arquivos


def planejar(admin: bool | None = None) -> Plano:
    """Lê o estado real de cada ajuste seguro e mede a limpeza. Só leitura (roda numa thread)."""
    admin = eh_admin() if admin is None else admin
    p = Plano()
    if not hardware_analyzer.aguardar_analise():       # 1ª vez neste PC: conhecer a máquina antes de decidir
        p.avisos.append("A análise deste PC pelo Hardware Analyzer ainda não terminou: os ajustes foram escolhidos "
                        "sem ela (só os da Otimização Segura, como antes).")
    for _grupo, t in catalogo.tweaks_seguros():
        e = t.get_estado()
        if not e.disponivel:
            p.indisponiveis.append((t, e.detalhe))
        elif e.aplicado is True:
            p.ja_aplicados.append(t)
        elif e.aplicado is False:
            dec = hardware_analyzer.decisao(t.id)
            if dec is not None and dec.get("politica") != "pode_aplicar":
                p.fora_pelo_analisador.append((t, dec))
            elif dec is None and getattr(t, "so_com_analisador", False):
                pass        # ajuste de máquina específica: sem o analisador para confirmar, não entra
            else:
                p.pendentes.append(t)
        else:
            p.indisponiveis.append((t, f"estado não pôde ser lido: {e.detalhe}"))
    _avisos_analisador(p)
    for a in limpeza.ALVOS:
        if a.id not in ALVOS_LIMPEZA:
            continue
        if a.requer_admin and not admin and not contexto.simular():
            p.avisos.append(f"{a.nome}: precisa de administrador; fica de fora")
            continue
        try:
            p.limpeza.append((a, limpeza.medir(a)))
        except Exception as e:
            p.avisos.append(f"{a.nome}: não foi possível medir ({e})")
    return p


def _avisos_analisador(p: Plano) -> None:
    if not p.fora_pelo_analisador:
        return
    bloq = [(t, d) for t, d in p.fora_pelo_analisador if d.get("politica") == "bloquear"]
    conf = [(t, d) for t, d in p.fora_pelo_analisador if d.get("politica") == "so_com_confirmacao"]
    desn = [t for t, d in p.fora_pelo_analisador if d.get("politica") == "nao_sugerir"]
    for t, d in bloq:
        p.avisos.append(f"Hardware Analyzer bloqueou \"{t.nome}\" neste PC: {d.get('justificativa', '')}")
    for t, d in conf:
        p.avisos.append(f"\"{t.nome}\" ficou de fora (pede confirmação neste PC; aplique pela aba Ajustes se "
                        f"quiser): {d.get('justificativa', '')}")
    if desn:
        p.avisos.append(f"{len(desn)} ajuste(s) não fazem diferença neste PC segundo o Hardware Analyzer e ficaram de "
                        f"fora: " + ", ".join(t.nome for t in desn))
    logger.info("Otimizar ao máximo", f"Hardware Analyzer: {len(p.fora_pelo_analisador)} ajuste(s) fora do lote")


def executar(plano: Plano, progresso=lambda i, n, txt: None, confirmar_sem_ponto=lambda msg: False,
            ligar_protecao=lambda msg: False) -> dict | None:
    """Aplica os ajustes (um lote, com ponto de restauração) e limpa. None = cancelado pelo usuário
    (sem ponto de restauração e você escolheu não continuar): nada foi alterado."""
    ajustes, resultados = [], []
    if plano.pendentes:
        res = aplicador.executar_lote([(t, aplicador.APLICAR) for t in plano.pendentes], progresso=progresso,
                                      confirmar_sem_ponto=confirmar_sem_ponto, origem="Otimizar ao máximo",
                                      ligar_protecao=ligar_protecao)
        if res is None:
            return None
        resultados = res
        ajustes = [{"id": r.tweak.id, "nome": r.tweak.nome, "ok": r.resultado.ok,
                    "requer_reinicio": r.tweak.requer_reinicio, "mensagem": r.resultado.mensagem} for r in res]
    limpos = []
    for i, (alvo, med) in enumerate(plano.limpeza, start=1):
        progresso(i - 1, len(plano.limpeza), f"Limpando: {alvo.nome}")
        try:
            limpos.append(limpeza.limpar(alvo, med))
        except Exception as e:
            logger.registrar(alvo.nome, "?", "limpeza", False, f"exceção inesperada: {e}")
            limpos.append(limpeza.ResultadoLimpeza(alvo, 0, 0, med.n, f"Erro inesperado: {e}"))
    return {"resultados": resultados, "ajustes": ajustes, "limpeza": limpos,
            "limpeza_bytes": sum(r.bytes_liberados for r in limpos),
            "limpeza_arquivos": sum(r.apagados for r in limpos),
            "requer_reinicio": any(a["ok"] and a["requer_reinicio"] for a in ajustes)}
