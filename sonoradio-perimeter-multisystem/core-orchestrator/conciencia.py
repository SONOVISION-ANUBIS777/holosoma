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
from collections import deque
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from intenciones import EscaleraIntenciones
    from memoria import MemoriaPerimetro
    from prediccion import PredictorRiesgo

PESO_SEVERIDAD = {"info": 2.0, "low": 5.0, "medium": 12.0, "high": 22.0, "emergency": 40.0}
DECAIMIENTO = 0.90  # por ciclo de pensamiento, la calma vuelve poco a poco
DECAIMIENTO_IMPULSO = 0.80  # el impulso (momentum) se disipa más rápido
UMBRAL_PATRULLA = 35.0  # nivel de alerta que dispara la iniciativa propia
ENFRIAMIENTO_PATRULLA_S = 120.0  # mínimo entre patrullas automáticas de la misma zona
CICLOS_REAPRENDER = 20  # la memoria se refresca cada 20 ciclos de pensamiento


class Conciencia:
    def __init__(self, intervalo_s: float = 10.0) -> None:
        self.intervalo_s = intervalo_s
        self.niveles: dict[str, float] = {}  # zona -> nivel de alerta 0..100
        self.foco = ""
        self.nivel_global = 0.0
        self.pensamiento = "Despertando: observando el perímetro."
        self.ciclos = 0
        self._ultima_patrulla: dict[str, float] = {}
        self._impulsos: dict[str, float] = {}
        self._cola_impulsos: dict[str, deque] = {}
        self.riesgos: dict[str, float] = {}
        self.intenciones_activas: list[str] = []
        self._al_estado: Callable[[str, dict], Awaitable[None]] | None = None
        self._al_patrulla: Callable[[str, float], Awaitable[None]] | None = None
        self._al_disuadir: Callable[[str, float], Awaitable[None]] | None = None
        self._al_escalar: Callable[[str, float, float], Awaitable[None]] | None = None
        self.memoria: MemoriaPerimetro | None = None
        self.predictor: PredictorRiesgo | None = None
        self.escalera: EscaleraIntenciones | None = None

    def conectar(
        self,
        al_estado: Callable[[str, dict], Awaitable[None]],
        al_patrulla: Callable[[str, float], Awaitable[None]],
    ) -> None:
        """Conecta la mente con el cuerpo: difusión por el bus y patrullas del enjambre."""
        self._al_estado = al_estado
        self._al_patrulla = al_patrulla

    def conectar_acciones(
        self,
        al_disuadir: Callable[[str, float], Awaitable[None]],
        al_escalar: Callable[[str, float, float], Awaitable[None]],
    ) -> None:
        """Habilidades de la escalera de intenciones: disuasión directa y 911 asistido."""
        self._al_disuadir = al_disuadir
        self._al_escalar = al_escalar

    def montar(self, memoria: MemoriaPerimetro, predictor: PredictorRiesgo, escalera: EscaleraIntenciones) -> None:
        """Monta los módulos cognitivos: memoria, predicción y escalera de intenciones."""
        self.memoria = memoria
        self.predictor = predictor
        self.escalera = escalera

    # ---------- percepción ----------
    async def observar(self, zona: str, severidad: str, confianza: float) -> float:
        """Cada evento real sube el nivel de alerta y el impulso (momentum) de su zona."""
        peso = PESO_SEVERIDAD.get(severidad, 5.0)
        incremento = peso * max(0.0, min(1.0, confianza))
        nivel = min(100.0, self.niveles.get(zona, 0.0) + incremento)
        self.niveles[zona] = nivel
        self._impulsos[zona] = min(100.0, self._impulsos.get(zona, 0.0) + incremento)
        cola = self._cola_impulsos.setdefault(zona, deque(maxlen=60))
        cola.append((time.time(), self._impulsos[zona]))
        return nivel

    # ---------- pensamiento ----------
    def _decaer(self) -> None:
        self.niveles = {z: n * DECAIMIENTO for z, n in self.niveles.items() if n * DECAIMIENTO >= 1.0}
        self._impulsos = {
            z: i * DECAIMIENTO_IMPULSO for z, i in self._impulsos.items() if i * DECAIMIENTO_IMPULSO >= 0.5
        }

    def _elegir_foco(self) -> tuple[str, float]:
        if not self.niveles:
            return "", 0.0
        return max(self.niveles.items(), key=lambda kv: (kv[1], kv[0]))

    async def pensar(self) -> None:
        self.ciclos += 1
        self._decaer()
        if self.memoria and self.ciclos % CICLOS_REAPRENDER == 0:
            self.memoria.aprender()  # sigue aprendiendo de la bitácora real
        self.foco, self.nivel_global = self._elegir_foco()
        if not self.foco:
            self.pensamiento = "Perímetro en calma. Todo bajo vigilancia."
            self.riesgos = {}
            self.intenciones_activas = []
            return

        # predicción: nivel + impulso + memoria histórica de la zona a esta hora
        if self.predictor:
            self.riesgos = self.predictor.riesgos(self.niveles, self._impulsos, self.memoria)
        riesgo_foco = self.riesgos.get(self.foco, self.nivel_global)

        ahora = time.time()
        acciones: list[str] = []

        # patrulla (iniciativa original, con su propio enfriamiento)
        if (
            self.nivel_global >= UMBRAL_PATRULLA
            and ahora - self._ultima_patrulla.get(self.foco, 0.0) >= ENFRIAMIENTO_PATRULLA_S
        ):
            self._ultima_patrulla[self.foco] = ahora
            if self._al_patrulla:
                await self._al_patrulla(self.foco, self.nivel_global)
            acciones.append("patrulla")

        # escalera de intenciones: disuasión directa y 911 asistido
        if self.escalera:
            for accion in self.escalera.decidir(self.foco, self.nivel_global, riesgo_foco, ahora):
                if accion == "patrulla":
                    continue  # ya se gestionó arriba
                if accion == "disuasion" and self._al_disuadir:
                    await self._al_disuadir(self.foco, self.nivel_global)
                    self.escalera.marcar(self.foco, accion, ahora)
                    acciones.append(accion)
                elif accion == "escalar_911" and self._al_escalar:
                    await self._al_escalar(self.foco, self.nivel_global, riesgo_foco)
                    self.escalera.marcar(self.foco, accion, ahora)
                    acciones.append(accion)

        self.intenciones_activas = acciones
        impulso = self._impulsos.get(self.foco, 0.0)
        if "escalar_911" in acciones:
            self.pensamiento = (
                f"Riesgo previsto {riesgo_foco:.0f}% en {self.foco}: "
                "propongo 911 asistido y espero confirmación humana."
            )
        elif "disuasion" in acciones:
            self.pensamiento = (
                f"Alerta {self.nivel_global:.0f}% en {self.foco} (riesgo {riesgo_foco:.0f}%): "
                "disuasión directa en la zona."
            )
        elif "patrulla" in acciones:
            self.pensamiento = (
                f"Alerta {self.nivel_global:.0f}% en {self.foco} (impulso {impulso:.0f}): "
                "patrulla en camino, atención al máximo."
            )
        else:
            self.pensamiento = (
                f"Atención en {self.foco} (alerta {self.nivel_global:.0f}%, riesgo {riesgo_foco:.0f}%). "
                "Continúo observando."
            )

    # ---------- expresión ----------
    def estado(self, nodos: int = 0) -> dict[str, Any]:
        estado: dict[str, Any] = {
            "ciclos": self.ciclos,
            "foco": self.foco,
            "nivel_global": round(self.nivel_global, 1),
            "pensamiento": self.pensamiento,
            "niveles": {z: round(n, 1) for z, n in self.niveles.items()},
            "impulsos": {z: round(i, 1) for z, i in self._impulsos.items()},
            "riesgos": self.riesgos,
            "intenciones": self.intenciones_activas,
            "nodos": nodos,
        }
        if self.memoria:
            estado["memoria"] = self.memoria.resumen()
        return estado

    def habilidades(self) -> dict[str, Any]:
        """Autoconocimiento: qué módulos y capacidades tiene esta mente ahora mismo."""
        memoria_txt = (
            "perfiles históricos por zona y hora desde la bitácora "
            f"({self.memoria.resumen()['eventos_aprendidos']} eventos)"
            if self.memoria
            else "no montada"
        )
        return {
            "percepcion": "cada evento real sube la alerta de su zona (peso por severidad x confianza)",
            "impulso": "mide cuánto está subiendo la alerta (momentum) para anticipar el riesgo",
            "memoria": memoria_txt,
            "prediccion": self.predictor.explicacion() if self.predictor else "no montada",
            "intenciones": {
                "patrulla": "nivel ≥ 35: tarea real al enjambre de agentes",
                "disuasion": "nivel ≥ 60 o riesgo ≥ 65: voz + tono reales en la zona",
                "escalar_911": "riesgo/nivel ≥ 80: propone 911 asistido (siempre con confirmación humana)",
            },
            "iniciativa": "piensa sola cada ciclo, elige su foco y actúa sin que nadie se lo pida",
            "intenciones_activas": self.intenciones_activas,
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
