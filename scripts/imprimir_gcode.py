#!/usr/bin/env python3
"""Envia um .gcode para uma impressora Marlin (Ender-3 S1) pela porta serial USB.

    python imprimir_gcode.py arquivo.gcode [--porta /dev/cu.usbserial-1120] [--baud 115200]
                             [--mesa 60] [--bico 220] [--conferir | --teste] [--forcar]

Pre-voo (sempre, antes de abrir a porta): mostra as temperaturas que o arquivo pede contra --mesa/--bico e o tamanho
contra o volume da Ender-3 S1 (220 x 220 x 270 mm). Movimento fora do volume ou G-code em polegadas: nao imprime
(--forcar passa por cima). --conferir faz so o pre-voo, sem tocar na impressora.

Antes de mandar o G-code, aquece a mesa (--mesa, padrao 60) e o bico (--bico, padrao 220) e espera chegar.
As temperaturas do proprio G-code (M104/M109/M140/M190 com alvo > 0) sao ignoradas; so --mesa e --bico valem.
--teste  nao aquece nem move: so lê o G-code, abre a porta e confirma que a impressora responde (M115).
Ctrl-C desliga bico e mesa (M104 S0, M140 S0) e solta os motores (M84).
"""
import argparse
import glob
import re
import sys
import time
from collections.abc import Iterable
from pathlib import Path
from typing import NamedTuple

import serial

OK = re.compile(rb"^(ok|Error|!!)")


def achar_porta() -> str:
    portas = sorted(glob.glob("/dev/cu.usbserial*") + glob.glob("/dev/cu.wchusbserial*"))
    if len(portas) != 1:
        sys.exit(f"esperava 1 porta serial USB, achei {len(portas)}: {portas}. Use --porta.")
    return portas[0]


AQUECE = re.compile(r"^M(104|109|140|190)\b")
ALVO = re.compile(r"[SR](\d+(?:\.\d+)?)")


def liga_aquecimento(cmd: str) -> bool:
    """True para M104/M109/M140/M190 com alvo > 0. Desligar (S0) passa: o fim do G-code precisa."""
    achou = AQUECE.match(cmd)
    alvo = ALVO.search(cmd)
    return bool(achou and alvo and float(alvo.group(1)) > 0)


def ler_linhas(caminho: Path) -> tuple[list[str], int]:
    """Comandos do G-code sem as temperaturas do fatiador: --mesa/--bico sao a unica fonte."""
    linhas: list[str] = []
    ignoradas = 0
    for bruta in caminho.read_text().splitlines():
        cmd = bruta.split(";", 1)[0].strip()
        if not cmd:
            continue
        if liga_aquecimento(cmd):
            ignoradas += 1
            continue
        linhas.append(cmd)
    return linhas, ignoradas


VOLUME = (220.0, 220.0, 270.0)          # area de impressao da Ender-3 S1, mm (X, Y, Z)
FOLGA = 0.01
PALAVRA = re.compile(r"([A-Z])\s*([-+]?(?:\d+\.?\d*|\.\d+))")
CAMADA = re.compile(r"^;\s*LAYER(:|_CHANGE)")       # marca de camada do Cura/Creality e do Prusa
EIXOS = "XYZ"

Ponto = tuple[float, float, float]


class Caixa(NamedTuple):
    menor: Ponto
    maior: Ponto

    def tamanho(self) -> Ponto:
        return (self.maior[0] - self.menor[0], self.maior[1] - self.menor[1], self.maior[2] - self.menor[2])


class Resumo(NamedTuple):
    mesa: tuple[float, ...]             # temperaturas > 0 pedidas pelo arquivo, na ordem em que aparecem
    bico: tuple[float, ...]
    movimentos: Caixa | None            # todo lugar aonde o bico vai (posicao da maquina)
    peca: Caixa | None                  # so onde extruda; depois da primeira marca de camada, se o arquivo tiver
    arcos: int
    polegadas: bool


class _Caixa:
    def __init__(self) -> None:
        self.valores: list[list[float]] = [[], [], []]

    def somar(self, eixo: int, valor: float) -> None:
        lista = self.valores[eixo]
        lista[:] = [min(lista[0], valor), max(lista[1], valor)] if lista else [valor, valor]

    def fechar(self) -> Caixa | None:
        if not all(self.valores):
            return None
        x, y, z = self.valores
        return Caixa((x[0], y[0], z[0]), (x[1], y[1], z[1]))


def resumir(brutas: Iterable[str]) -> Resumo:
    """Le o G-code como a impressora o faria (G28, G90/G91, M82/M83, G92) e junta temperaturas e limites."""
    mesa: dict[float, None] = {}
    bico: dict[float, None] = {}
    movimentos, tudo, camadas = _Caixa(), _Caixa(), _Caixa()
    posicao: list[float | None] = [None, None, None]     # posicao da maquina; None ate G28 ou um absoluto
    desvio = [0.0, 0.0, 0.0]                             # maquina = logica + desvio (G92)
    e = 0.0
    relativo = e_relativo = polegadas = em_camada = False
    arcos = 0
    for bruta in brutas:
        if CAMADA.match(bruta):
            em_camada = True
        achadas = PALAVRA.findall(bruta.split(";", 1)[0].upper())
        if not achadas:
            continue
        letra, numero = achadas[0]
        codigo = f"{letra}{int(float(numero))}"
        args = {k: float(v) for k, v in achadas[1:]}
        if codigo in ("M104", "M109", "M140", "M190"):
            alvo = args.get("S", args.get("R", 0.0))
            if alvo > 0:
                (mesa if codigo in ("M140", "M190") else bico)[alvo] = None
        elif codigo in ("G90", "G91"):
            relativo = e_relativo = codigo == "G91"
        elif codigo in ("M82", "M83"):
            e_relativo = codigo == "M83"
        elif codigo == "G20":
            polegadas = True
        elif codigo == "G28":
            quais = [k for k in EIXOS if re.search(rf"\b{k}", bruta.split(";", 1)[0].upper())] or list(EIXOS)
            for k in quais:
                posicao[EIXOS.index(k)], desvio[EIXOS.index(k)] = 0.0, 0.0
        elif codigo == "G92":
            e = args.get("E", e)
            for i, k in enumerate(EIXOS):
                atual = posicao[i]
                if k in args and atual is not None:
                    desvio[i] = atual - args[k]
        elif codigo in ("G0", "G1", "G2", "G3"):
            arcos += codigo in ("G2", "G3")
            antes = list(posicao)
            for i, k in enumerate(EIXOS):
                if k not in args:
                    continue
                atual = posicao[i]
                if not relativo:
                    posicao[i] = args[k] + desvio[i]
                elif atual is not None:
                    posicao[i] = atual + args[k]
                novo = posicao[i]
                if novo is not None:
                    movimentos.somar(i, novo)
            avanco = 0.0
            if "E" in args:
                avanco = args["E"] if e_relativo else args["E"] - e
                e = e + args["E"] if e_relativo else args["E"]
            if avanco > 0 and ("X" in args or "Y" in args):
                for ponto in (antes, posicao):
                    for i, valor in enumerate(ponto):
                        if valor is not None:
                            tudo.somar(i, valor)
                            if em_camada:
                                camadas.somar(i, valor)
    return Resumo(tuple(mesa), tuple(bico), movimentos.fechar(), camadas.fechar() or tudo.fechar(), arcos, polegadas)


def fora_do_volume(resumo: Resumo) -> list[str]:
    """O que impede imprimir: movimento fora da area ou unidade errada. Vazio = pode."""
    problemas = ["G-code em polegadas (G20): fatie em milimetros"] if resumo.polegadas else []
    caixa = resumo.movimentos
    if caixa is None:
        return [*problemas, "nenhum movimento com posicao conhecida: nao da para conferir o tamanho"]
    for eixo, menor, maior, limite in zip(EIXOS, caixa.menor, caixa.maior, VOLUME):
        if menor < -FOLGA or maior > limite + FOLGA:
            problemas.append(f"{eixo} vai de {menor:g} a {maior:g} mm, fora de 0 a {limite:g}")
    return problemas


def _temperatura(nome: str, arquivo: tuple[float, ...], usada: int) -> str:
    if not arquivo:
        return f"{nome}: o arquivo nao pede nenhuma; vai usar {usada} C"
    pedidas = ", ".join(f"{v:g}" for v in arquivo)
    igual = all(v == usada for v in arquivo)
    return f"{nome}: arquivo pede {pedidas} C; vai usar {usada} C{'' if igual else '   <-- DIFERENTE'}"


def relatorio(resumo: Resumo, mesa: int, bico: int) -> list[str]:
    linhas = [_temperatura("mesa", resumo.mesa, mesa), _temperatura("bico", resumo.bico, bico)]
    volume = " x ".join(f"{v:g}" for v in VOLUME)
    if resumo.peca is None:
        linhas.append(f"tamanho: o arquivo nao extruda nada (volume {volume} mm)")
    else:
        x, y, z = resumo.peca.tamanho()
        linhas.append(f"peca: {x:.1f} x {y:.1f} mm, altura {resumo.peca.maior[2]:.1f} mm (volume {volume} mm); "
                      f"X {resumo.peca.menor[0]:.1f} a {resumo.peca.maior[0]:.1f}, "
                      f"Y {resumo.peca.menor[1]:.1f} a {resumo.peca.maior[1]:.1f}")
    if resumo.arcos:
        linhas.append(f"aviso: {resumo.arcos} arcos G2/G3, so os pontos finais entram na conta do tamanho")
    return [*linhas, *(f"FORA: {p}" for p in fora_do_volume(resumo))]


def esperar_ok(porta: serial.Serial, limite_s: float = 600.0) -> str:
    """Le ate chegar 'ok' (ou erro). M109/M190 demoram: o Marlin so responde ok quando a temperatura chega."""
    fim = time.monotonic() + limite_s
    ultima = ""
    while time.monotonic() < fim:
        linha = porta.readline().strip()
        if not linha:
            continue
        ultima = linha.decode(errors="replace")
        if ultima.startswith(("Error", "!!")):
            raise RuntimeError(f"impressora recusou: {ultima}")
        if OK.match(linha):
            return ultima
    raise TimeoutError("sem 'ok' da impressora")


def abrir(nome: str, baud: int) -> serial.Serial:
    porta = serial.Serial(nome, baud, timeout=1)
    time.sleep(2.5)              # abrir a porta reinicia a placa
    porta.reset_input_buffer()
    return porta


def enviar(porta: serial.Serial, cmd: str) -> str:
    porta.write(cmd.encode() + b"\n")
    return esperar_ok(porta)


def desligar(porta: serial.Serial) -> None:
    for cmd in ("M104 S0", "M140 S0", "M107", "M84"):
        porta.write(cmd.encode() + b"\n")
        time.sleep(0.2)


def preaquecer(porta: serial.Serial, mesa: int, bico: int) -> None:
    """Liga mesa e bico juntos e so segue quando os dois chegam na temperatura."""
    enviar(porta, f"M140 S{mesa}")
    enviar(porta, f"M104 S{bico}")
    print(f"aquecendo: mesa {mesa} C, bico {bico} C ...", flush=True)
    enviar(porta, f"M190 S{mesa}")
    enviar(porta, f"M109 S{bico}")
    print("temperaturas atingidas", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("gcode", type=Path)
    ap.add_argument("--porta")
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--mesa", type=int, default=60, help="temperatura da mesa (C)")
    ap.add_argument("--bico", type=int, default=220, help="temperatura do bico (C)")
    modo = ap.add_mutually_exclusive_group()
    modo.add_argument("--teste", action="store_true", help="abre a porta e pede M115; nao aquece nem move")
    modo.add_argument("--conferir", action="store_true", help="so o pre-voo do arquivo; nao toca na impressora")
    ap.add_argument("--forcar", action="store_true", help="imprimir mesmo com o pre-voo apontando FORA")
    args = ap.parse_args()

    linhas, ignoradas = ler_linhas(args.gcode)
    resumo = resumir(args.gcode.read_text().splitlines())
    print("pre-voo:", *relatorio(resumo, args.mesa, args.bico), sep="\n  ", flush=True)
    impede = fora_do_volume(resumo)
    if args.conferir:
        sys.exit(1 if impede else 0)
    if impede and not args.forcar:
        sys.exit("nada foi enviado para a impressora (--forcar para imprimir assim mesmo)")
    porta = abrir(args.porta or achar_porta(), args.baud)
    porta.write(b"M115\n")
    info = esperar_ok(porta, 10)
    print(f"{len(linhas)} comandos; impressora respondeu ({info})", flush=True)
    print(f"{ignoradas} comandos de temperatura do G-code ignorados; valem mesa {args.mesa} C e bico {args.bico} C", flush=True)
    if args.teste:
        porta.close()
        return

    inicio = time.monotonic()
    try:
        preaquecer(porta, args.mesa, args.bico)
        for i, cmd in enumerate(linhas, 1):
            enviar(porta, cmd)
            if i % 200 == 0 or i == len(linhas):
                print(f"{i}/{len(linhas)}  {100 * i / len(linhas):5.1f}%  {time.monotonic() - inicio:6.0f}s", flush=True)
    except (KeyboardInterrupt, RuntimeError, TimeoutError) as erro:
        print(f"\nparando: {erro!r}", flush=True)
        desligar(porta)
        sys.exit(1)
    finally:
        porta.close()
    print("impressao enviada por completo", flush=True)


if __name__ == "__main__":
    main()
