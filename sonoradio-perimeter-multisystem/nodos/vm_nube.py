"""VM en la nube real: arranca y controla nodos del enjambre por SSH.

Sin dependencias extra: usa el cliente `ssh` del sistema con llave privada.
Configura en .env:
  VM_HOST, VM_USER, VM_SSH_PORT (22), VM_KEY (~/.ssh/id_ed25519)
  ORQUESTADOR_PUBLICO (la ruta WS que el agente de la VM usará para el bus)
"""

from __future__ import annotations

import os
import shlex
import subprocess
from pathlib import Path
from typing import Any

NODOS = Path(__file__).resolve().parent


class VmError(RuntimeError):
    pass


def _destino() -> str:
    return _base()[-1]


def _base() -> list[str]:
    host = os.environ.get("VM_HOST", "")
    usuario = os.environ.get("VM_USER", "root")
    if not host:
        raise VmError("Configura VM_HOST y VM_USER en .env")
    args = ["ssh", "-o", "StrictHostKeyChecking=accept-new", "-o", "ConnectTimeout=15"]
    puerto = os.environ.get("VM_SSH_PORT", "")
    if puerto:
        args += ["-p", puerto]
    llave = os.environ.get("VM_KEY", "")
    if llave:
        args += ["-i", str(Path(llave).expanduser())]
    return args + [f"{usuario}@{host}"]


def _ejecutar(comando_remoto: str, timeout: int = 60) -> str:
    try:
        proc = subprocess.run([*_base(), comando_remoto], capture_output=True, text=True, timeout=timeout, check=False)
    except FileNotFoundError as exc:
        raise VmError("no hay cliente ssh en esta máquina") from exc
    except subprocess.TimeoutExpired as exc:
        raise VmError(f"timeout de SSH: {comando_remoto[:60]}") from exc
    if proc.returncode != 0:
        raise VmError(f"SSH devolvió {proc.returncode}: {proc.stderr.strip()[-300:]}")
    return proc.stdout.strip()


def _copiar(archivo: str) -> None:
    origen = NODOS / archivo
    destino = f"~/sonoradio/{archivo}"
    opciones = _base()[1:-1]
    try:
        proc = subprocess.run(
            ["scp", *opciones, str(origen), f"{_destino()}:{destino}"],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
    except FileNotFoundError as exc:
        raise VmError("no hay cliente scp en esta máquina") from exc
    if proc.returncode != 0:
        raise VmError(f"scp falló: {proc.stderr.strip()[-300:]}")


def arrancar_agente(capacidades: str = "shell,http,eco", dots: int = 0) -> dict[str, Any]:
    """Copia el agente a la VM y lo deja corriendo (persistente con nohup)."""
    ruta_bus = os.environ.get("ORQUESTADOR_PUBLICO", "")
    if not ruta_bus:
        raise VmError("Configura ORQUESTADOR_PUBLICO (ej: ws://TU-IP-O-VPN:8080/ws/bus) en .env")

    host = os.environ.get("VM_HOST", "nube")
    _ejecutar("mkdir -p ~/sonoradio")
    for archivo in ("agente.py", "malla.py", "dot.py"):
        _copiar(archivo)
    _ejecutar("command -v python3 >/dev/null || (apt-get update -qq && apt-get install -y -qq python3)")
    _ejecutar("python3 -m pip install --quiet websockets httpx 2>/dev/null || pip3 install --quiet websockets httpx")
    _ejecutar("pkill -f 'sonoradio/agente.py' 2>/dev/null; pkill -f 'sonoradio/dot.py' 2>/dev/null; true")
    comando = (
        f"nohup python3 ~/sonoradio/agente.py --id vm-{host}"
        f" --rutas {shlex.quote(ruta_bus)} --cap {shlex.quote(capacidades)}"
        f" > ~/sonoradio/agente.log 2>&1 &"
    )
    _ejecutar(comando)
    salida: dict[str, Any] = {"vm": host, "agente": f"vm-{host}", "capacidades": capacidades}

    if dots > 0:
        _ejecutar(
            f"nohup python3 ~/sonoradio/dot.py --n {int(dots)} --rutas {shlex.quote(ruta_bus)}"
            f" --cap {shlex.quote(capacidades)} > ~/sonoradio/dots.log 2>&1 &"
        )
        salida["dots"] = dots
    return salida


def estado_vm() -> dict[str, Any]:
    arriba = _ejecutar("uptime -p 2>/dev/null || uptime", timeout=20)
    procesos = _ejecutar("pgrep -af 'agente.py|dot.py' || echo '(sin agentes en marcha)'", timeout=20)
    bitacora = _ejecutar("tail -n 15 ~/sonoradio/agente.log 2>/dev/null || echo '(sin log)'", timeout=20)
    return {"vm": os.environ.get("VM_HOST", ""), "uptime": arriba, "procesos": procesos, "log": bitacora}


def apagar_agente() -> dict[str, Any]:
    _ejecutar("pkill -f 'agente.py'; pkill -f 'dot.py'; true")
    return {"vm": os.environ.get("VM_HOST", ""), "detenido": True}
