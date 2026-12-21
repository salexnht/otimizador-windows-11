"""PresentMon FALSO para os testes: imita o console (argumentos e CSV no formato da 2.6.0), sem ETW,
sem administrador e sem tocar o Windows.

    python presentmon_falso.py --modo <modo> [--fps 100] [--travadas 3] <argumentos do PresentMon>

Modos:
    normal      CSV com --timed segundos de quadros (a --fps), sai com 0
    travadas    como normal, com quadros de 60 ms em posições conhecidas (--travadas N, a cada 500 quadros)
    nao_exibidos  como normal, 1 em cada 10 quadros com DisplayedTime = NA
    swapchains  duas swapchains (a 2ª com 1/4 dos quadros)
    v23         cabeçalho com os nomes da 2.3 (FrameTime, CPUBusy, GPUBusy)
    perdidos    como normal + aviso de eventos perdidos no console
    erro        mensagem de erro, sai com 3, sem CSV
    sem_csv     sai com 0 sem escrever nada
    vazio       só o cabeçalho
    truncado    última linha cortada no meio
    colunas     cabeçalho desconhecido
    metade      grava metade da duração e sai (imita o jogo fechando)
    trava       fica parado (testa o vigia); nunca escreve
    lento       escreve normalmente mas demora --demora segundos para sair
"""

import argparse
import sys
import time

CAB = ("Application,ProcessID,SwapChainAddress,PresentRuntime,SyncInterval,PresentFlags,AllowsTearing,"
       "PresentMode,CPUStartTime,MsCPUBusy,MsCPUWait,MsGPULatency,MsGPUTime,MsGPUBusy,MsGPUWait,"
       "DisplayLatency,DisplayedTime,MsAnimationError,AnimationTime,MsBetweenPresents,MsInPresentAPI,"
       "MsBetweenDisplayChange,MsUntilDisplayed")
CAB_V23 = ("Application,ProcessID,SwapChainAddress,PresentRuntime,SyncInterval,PresentFlags,AllowsTearing,"
           "PresentMode,CPUStartTime,FrameTime,CPUBusy,CPUWait,GPULatency,GPUTime,GPUBusy,GPUWait,"
           "DisplayLatency,DisplayedTime,AnimationError,ClickToPhotonLatency")


def linha(pid, sc, t, ms, cpu, gpu, exibido=True):
    d = f"{ms:.4f}" if exibido else "NA"
    return (f"jogo.exe,{pid},{sc},DXGI,1,0,0,Hardware: Independent Flip,{t:.4f},{cpu:.4f},0.1000,0.5000,"
            f"{gpu:.4f},{gpu:.4f},0.1000,5.0000,{d},0.0000,{t:.4f},{ms:.4f},0.0500,{d},1.0000")


def linha_v23(pid, sc, t, ms, cpu, gpu):
    return (f"jogo.exe,{pid},{sc},DXGI,1,0,0,Hardware: Independent Flip,{t:.4f},{ms:.4f},{cpu:.4f},0.1,0.5,"
            f"{gpu:.4f},{gpu:.4f},0.1,5.0,{ms:.4f},0.0,NA")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--modo", default="normal")
    p.add_argument("--fps", type=float, default=100.0)
    p.add_argument("--travadas", type=int, default=3)
    p.add_argument("--demora", type=float, default=0.0)
    p.add_argument("--process_id", type=int, default=0)
    p.add_argument("--output_file")
    p.add_argument("--timed", type=float, default=1.0)
    a, _resto = p.parse_known_args()
    m = a.modo
    if m == "trava":
        while True:
            time.sleep(1)
    if m == "erro":
        sys.stderr.write("error: failed to start trace session (falso)\n")
        sys.exit(3)
    if m == "sem_csv":
        sys.exit(0)
    ms = 1000.0 / a.fps
    n = int(a.timed * a.fps)
    if m == "metade":
        n //= 2
    linhas = [CAB_V23 if m == "v23" else CAB]
    if m == "colunas":
        linhas = ["Programa,Id,Quadro", "jogo.exe,1,10.0"]
    elif m != "vazio":
        t = 0.0
        for i in range(n):
            q = ms
            if m == "travadas" and i > 0 and i % 500 == 0 and i // 500 <= a.travadas:
                q = 60.0
            if m == "v23":
                linhas.append(linha_v23(a.process_id, "0x1", t, q, ms * 0.4, ms * 0.95))
            else:
                linhas.append(linha(a.process_id, "0x1", t, q, ms * 0.4, ms * 0.95,
                                    exibido=not (m == "nao_exibidos" and i % 10 == 9)))
            if m == "swapchains" and i % 4 == 0:
                linhas.append(linha(a.process_id, "0x2", t, ms * 4, ms, ms))
            t += q
    texto = "\n".join(linhas) + "\n"
    if m == "truncado":
        texto = texto[:-1]
        texto = texto[: texto.rfind(",", 0, len(texto) - 20)]   # corta a última linha no meio
    with open(a.output_file, "w", encoding="utf-8", newline="") as f:
        f.write(texto)
    if m == "perdidos":
        sys.stderr.write("warning: 120 lost events detected; results may be incomplete\n")
    time.sleep(0.2 + a.demora)
    sys.exit(0)


if __name__ == "__main__":
    main()
