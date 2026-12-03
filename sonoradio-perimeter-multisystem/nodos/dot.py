"""Enjambre real de "dots": lanza N nodos agente en esta máquina, cada uno con
su propio id y ruta. Útil como enjambre local o como flota de una VM.

Uso:
  python3 dot.py --n 5 --rutas ws://192.168.1.10:8080/ws/bus --cap eco,shell
"""

from __future__ import annotations

import argparse
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

AGENTE = Path(__file__).parent / "agente.py"


def main() -> None:
    parser = argparse.ArgumentParser(description="Lanza un enjambre de dots (nodos agente)")
    parser.add_argument("--n", type=int, default=3, help="cuántos dots lanzar")
    parser.add_argument("--rutas", required=True, help="rutas WS separadas por coma")
    parser.add_argument("--cap", default="eco", help="capacidades de cada dot")
    parser.add_argument("--prefijo", default="dot", help="prefijo del id")
    args = parser.parse_args()

    hijos: list[subprocess.Popen] = []
    for i in range(max(1, args.n)):
        ident = f"{args.prefijo}-{i + 1}-{int(time.time()) % 10000}"
        hijo = subprocess.Popen(
            [sys.executable, str(AGENTE), "--rutas", args.rutas, "--cap", args.cap, "--id", ident],
            env={**os.environ, "PYTHONUNBUFFERED": "1"},
        )
        hijos.append(hijo)
        print(f"[dot] {ident} lanzado (pid {hijo.pid})")

    def apagar(_sig: int, _marco: object) -> None:
        for h in hijos:
            h.terminate()
        sys.exit(0)

    signal.signal(signal.SIGINT, apagar)
    signal.signal(signal.SIGTERM, apagar)

    print(f"[dot] enjambre de {len(hijos)} nodos en marcha. Ctrl+C para detenerlos.")
    for h in hijos:
        h.wait()


if __name__ == "__main__":
    main()
