"""Nodo agente real del enjambre SonoRadio.

Se conecta al bus por rutas alternativas (malla.py), anuncia sus capacidades y
ejecuta tareas de verdad:
  · shell  → ejecuta un comando en la máquina del nodo (timeout 60 s)
  · http   → hace una petición GET/POST y devuelve código + cuerpo
  · eco    → devuelve el payload (prueba de vida del enjambre)

Uso:
  pip install websockets httpx
  python3 agente.py --rutas ws://192.168.1.10:8080/ws/bus --cap shell,eco --rest http://192.168.1.10:8080
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import time
import uuid

import httpx
from malla import ConexionPersistente

log = logging.getLogger("sonoradio.agente")


class NodoAgente:
    def __init__(self, id_nodo: str, rutas: list[str], capacidades: list[str], url_rest: str | None) -> None:
        self.id = id_nodo or f"agente-{uuid.uuid4().hex[:6]}"
        self.capacidades = capacidades
        self.rest = url_rest
        self.conexion = ConexionPersistente(self.id, rutas, self.al_mensaje, url_rest)

    # ---------- ejecución real de tareas ----------
    async def ejecutar(self, tarea: dict) -> tuple[bool, object]:
        tipo = tarea.get("tipo", "")
        payload = tarea.get("payload")
        if tipo == "shell":
            cadena = str((payload or {}).get("comando", "")).strip()
            if not cadena:
                return False, "comando vacío"
            proc = await asyncio.create_subprocess_shell(
                cadena, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT
            )
            try:
                salida, _ = await asyncio.wait_for(proc.communicate(), timeout=60)
                texto = salida.decode(errors="replace")[-4000:]
                return proc.returncode == 0, {"codigo": proc.returncode, "salida": texto}
            except asyncio.TimeoutError:
                proc.kill()
                return False, "timeout de 60 s"

        if tipo == "http":
            datos = payload or {}
            async with httpx.AsyncClient(timeout=30) as cliente:
                r = await cliente.request(
                    str(datos.get("metodo", "GET")), str(datos.get("url", "")), json=datos.get("cuerpo")
                )
                return r.status_code < 400, {"codigo": r.status_code, "cuerpo": r.text[-4000:]}

        if tipo == "eco":
            return True, {"eco": payload, "nodo": self.id, "ts": time.time()}

        return False, f"tipo de tarea desconocido para este nodo: {tipo}"

    # ---------- protocolo del enjambre ----------
    async def al_mensaje(self, mensaje: dict) -> None:
        tipo = mensaje.get("tipo", "")
        if tipo == "tarea_asignada" and mensaje.get("agente") == self.id:
            resultado_ok, resultado = await self.ejecutar(mensaje)
            await self.conexion.enviar(
                {
                    "tipo": "tarea_resultado",
                    "id_tarea": mensaje["id"],
                    "agente": self.id,
                    "ok": resultado_ok,
                    "resultado": resultado,
                }
            )

    async def correr(self) -> None:
        # conexion.correr() ya es un bucle infinito persistente; este await dura para siempre
        await self.conexion.correr()
        await asyncio.Event().wait()

    async def presentar(self) -> None:
        # el registro real lo hace el orquestador al ver agente_latido/agente_hola
        await self.conexion.enviar(
            {"tipo": "agente_hola", "id": self.id, "capacidades": self.capacidades, "rutas": self.conexion.rutas}
        )


async def principal() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description="Nodo agente del enjambre SonoRadio")
    parser.add_argument("--rutas", required=True, help="rutas WS separadas por coma (se prueban en orden alternado)")
    parser.add_argument("--cap", default="eco", help="capacidades separadas por coma: shell,http,eco")
    parser.add_argument("--rest", default=None, help="URL REST del orquestador (respaldo alternativo)")
    parser.add_argument("--id", default="", help="id del nodo (opcional)")
    args = parser.parse_args()

    agente = NodoAgente(
        id_nodo=args.id,
        rutas=[r.strip() for r in args.rutas.split(",") if r.strip()],
        capacidades=[c.strip() for c in args.cap.split(",") if c.strip()],
        url_rest=args.rest,
    )
    await agente.presentar()
    log.info("Agente %s en marcha (capacidades: %s)", agente.id, ",".join(agente.capacidades))
    await agente.correr()


if __name__ == "__main__":
    try:
        asyncio.run(principal())
    except KeyboardInterrupt:
        log.info("agente detenido")
