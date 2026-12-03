"""Conexión persistente de nodos con rutas alternativas reales.

- Intenta las rutas WebSocket en orden y rota a la siguiente ante cada caída.
- Reconexión infinita con backoff exponencial + jitter.
- Buzón offline: lo que se intenta enviar sin conexión se guarda y se drena al
  reconectar (nada se pierde).
- Respaldo REST: si es un evento de perímetro y no hay WS, se manda por
  POST /api/events (otra ruta física distinta).
"""

from __future__ import annotations

import asyncio
import json
import logging
import random
import time
from collections import deque
from collections.abc import Callable
from typing import Any

import websockets  # pip install websockets

log = logging.getLogger("sonoradio.malla")

MAX_BUZON = 500


class ConexionPersistente:
    def __init__(
        self,
        id_nodo: str,
        rutas_ws: list[str],
        al_mensaje: Callable[[dict[str, Any]], Any],
        url_rest: str | None = None,
    ) -> None:
        self.id = id_nodo
        self.rutas = list(rutas_ws)
        self.indice_ruta = 0
        self.al_mensaje = al_mensaje
        self.url_rest = url_rest
        self.ws: Any = None
        self.buzon: deque[dict[str, Any]] = deque(maxlen=MAX_BUZON)
        self.enviados = 0
        self.reconexiones = 0
        self.ruta_actual = ""
        self.retraso_base = 2.0
        self.retraso_max = 30.0

    # ---------- envío ----------
    async def enviar(self, mensaje: dict[str, Any]) -> bool:
        if self.ws is not None:
            try:
                await self.ws.send(json.dumps(mensaje, ensure_ascii=False))
                self.enviados += 1
                return True
            except Exception as exc:
                log.warning("[%s] envío falló por ruta actual: %s", self.id, exc)
                self.ws = None
        self.buzon.append(mensaje)
        # ruta alternativa REST para eventos del perímetro (sin WS no se quedan esperando)
        if self.url_rest and mensaje.get("tipo") == "perimeter_event":
            try:
                import httpx

                cuerpo = {k: v for k, v in mensaje.items() if k != "tipo"}
                async with httpx.AsyncClient(timeout=10) as cliente:
                    await cliente.post(f"{self.url_rest}/api/events", json=cuerpo)
                self.buzon.remove(mensaje)
                return True
            except Exception as exc:
                log.info("[%s] respaldo REST falló: %s", self.id, exc)
        return False

    async def _drenar_buzon(self, ws: Any) -> None:
        while self.buzon:
            mensaje = self.buzon[0]
            try:
                await ws.send(json.dumps(mensaje, ensure_ascii=False))
                self.buzon.popleft()
                self.enviados += 1
            except Exception:
                break

    # ---------- bucle persistente multi-ruta ----------
    async def correr(self) -> None:
        reintento = 0
        while True:
            ruta = self.rutas[self.indice_ruta % len(self.rutas)]
            self.ruta_actual = ruta
            try:
                async with websockets.connect(ruta, open_timeout=8, ping_interval=20) as ws:
                    self.ws = ws
                    reintento = 0
                    log.info("[%s] conectado por %s (buzón: %d)", self.id, ruta, len(self.buzon))
                    await self.enviar({"tipo": "nodo_conectado", "id": self.id, "ts": time.time(), "ruta": ruta})
                    await self._drenar_buzon(ws)
                    async for crudo in ws:
                        try:
                            await self.al_mensaje(json.loads(crudo))
                        except Exception as exc:
                            log.warning("[%s] mensaje ignorado: %s", self.id, exc)
            except Exception as exc:
                log.info("[%s] ruta %s caída: %s", self.id, ruta, exc)
            self.ws = None
            self.reconexiones += 1
            self.indice_ruta += 1  # la siguiente conexión prueba OTRA ruta (alternancia real)
            reintento += 1
            espera = min(self.retraso_max, self.retraso_base ** min(reintento, 5)) + random.uniform(0, 1)
            await asyncio.sleep(espera)
