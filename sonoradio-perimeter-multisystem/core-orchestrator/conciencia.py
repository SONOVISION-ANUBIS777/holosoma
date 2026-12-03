"""Conciencia del Sistema Inteligente de SonoRadio Perimeter.

Es la mente que converge todo: observa cada evento del perímetro, mantiene un
nivel de alerta vivo por zona (sube con cada evento, se enfría con el tiempo),
elige el foco de atención del sistema, piensa en voz alta por el bus
(`conciencia_estado`) y toma iniciativa real: cuando una zona acumula demasiada
alerta, solicita una patrulla del enjambre por su cuenta.

Sin simulaciones: sus decisiones crean tareas reales y sus estados llegan a
todos los paneles (mapa, orbe, enjambre) por el mismo bus.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import Any

PESO_SEVERIDAD = {"info": 2.0, "low": 5.0, "medium": 12.0, "high": 22.0, "emergency": 40.0}
DECAIMIENTO = 0.90  # por ciclo de pensamiento, la calma vuelve poco a poco
UMBRAL_PATRULLA = 35.0  # nivel de alerta que dispara la iniciativa propia
ENFRIAMIENTO_PATRULLA_S = 120.0  # mínimo entre patrullas automáticas de la misma zona


class Conciencia:
    def __init__(self, intervalo_s: float = 10.0) -> None:
        self.intervalo_s = intervalo_s
        self.niveles: dict[str, float] = {}  # zona -> nivel de alerta 0..100
        self.foco = ""
        self.nivel_global = 0.0
        self.pensamiento = "Despertando: observando el perímetro."
        self.ciclos = 0
        self._ultima_patrulla: dict[str, float] = {}
        self._al_estado: Callable[[str, dict], Awaitable[None]] | None = None
        self._al_patrulla: Callable[[str, float], Awaitable[None]] | None = None

    def conectar(
        self,
        al_estado: Callable[[str, dict], Awaitable[None]],
        al_patrulla: Callable[[str, float], Awaitable[None]],
    ) -> None:
        """Conecta la mente con el cuerpo: difusión por el bus y patrullas del enjambre."""
        self._al_estado = al_estado
        self._al_patrulla = al_patrulla

    # ---------- percepción ----------
    async def observar(self, zona: str, severidad: str, confianza: float) -> float:
        """Cada evento real sube el nivel de alerta de su zona."""
        peso = PESO_SEVERIDAD.get(severidad, 5.0)
        nivel = min(100.0, self.niveles.get(zona, 0.0) + peso * max(0.0, min(1.0, confianza)))
        self.niveles[zona] = nivel
        return nivel

    # ---------- pensamiento ----------
    def _decaer(self) -> None:
        self.niveles = {z: n * DECAIMIENTO for z, n in self.niveles.items() if n * DECAIMIENTO >= 1.0}

    def _elegir_foco(self) -> tuple[str, float]:
        if not self.niveles:
            return "", 0.0
        return max(self.niveles.items(), key=lambda kv: (kv[1], kv[0]))

    async def pensar(self) -> None:
        self.ciclos += 1
        self._decaer()
        self.foco, self.nivel_global = self._elegir_foco()
        if not self.foco:
            self.pensamiento = "Perímetro en calma. Todo bajo vigilancia."
            return
        ahora = time.time()
        if (
            self.nivel_global >= UMBRAL_PATRULLA
            and ahora - self._ultima_patrulla.get(self.foco, 0.0) >= ENFRIAMIENTO_PATRULLA_S
        ):
            self._ultima_patrulla[self.foco] = ahora
            if self._al_patrulla:
                await self._al_patrulla(self.foco, self.nivel_global)
            self.pensamiento = (
                f"Alerta {self.nivel_global:.0f}% en {self.foco}: patrulla en camino, atención al máximo."
            )
        else:
            self.pensamiento = f"Atención en {self.foco} (alerta {self.nivel_global:.0f}%). Continúo observando."

    # ---------- expresión ----------
    def estado(self, nodos: int = 0) -> dict[str, Any]:
        return {
            "ciclos": self.ciclos,
            "foco": self.foco,
            "nivel_global": round(self.nivel_global, 1),
            "pensamiento": self.pensamiento,
            "niveles": {z: round(n, 1) for z, n in self.niveles.items()},
            "nodos": nodos,
        }

    # ---------- vida ----------
    async def correr(self) -> None:
        while True:
            await asyncio.sleep(self.intervalo_s)
            try:
                await self.pensar()
                if self._al_estado:
                    await self._al_estado("conciencia_estado", self.estado())
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                print(f"[conciencia] ciclo ignorado: {exc}")
