#!/usr/bin/env python3
"""Envia um .gcode para uma impressora Marlin (Ender-3 S1) pela porta serial USB.

    python imprimir_gcode.py arquivo.gcode [--porta /dev/cu.usbserial-1120] [--baud 115200]
                             [--mesa 60] [--bico 220] [--teste]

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
from pathlib import Path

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
    ap.add_argument("--teste", action="store_true")
    args = ap.parse_args()

    linhas, ignoradas = ler_linhas(args.gcode)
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
