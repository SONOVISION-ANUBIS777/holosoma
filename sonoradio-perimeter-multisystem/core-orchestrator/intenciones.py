"""Escalera de intenciones de la conciencia: de la percepción a la acción real.

Cada nivel de alerta/riesgo habilita intenciones concretas y ejecutables:

- ``patrulla``     (nivel ≥ 35):  tarea real al enjambre de agentes.
- ``disuasion``    (nivel ≥ 60 o riesgo ≥ 65): voz + tono reales en la zona
                                    (mezclador de audio, sin pisar al locutor).
- ``escalar_911``  (riesgo ≥ 80 o nivel ≥ 80): propone 911 asistido, que SIEMPRE
                                    exige confirmación humana antes de emitirse.

Cada intención tiene su propio enfriamiento por zona para no repetirse.
"""

from __future__ import annotations

import time

ENFRIAMIENTOS_S = {"patrulla": 120.0, "disuasion": 60.0, "escalar_911": 300.0}
UMBRALES_NIVEL = {"patrulla": 35.0, "disuasion": 60.0, "escalar_911": 80.0}
UMBRALES_RIESGO = {"patrulla": 0.0, "disuasion": 65.0, "escalar_911": 80.0}


class EscaleraIntenciones:
    def __init__(self) -> None:
        self._ultimo_ejecutado: dict[tuple[str, str], float] = {}

    def decidir(self, zona: str, nivel: float, riesgo: float, ahora: float | None = None) -> list[str]:
        """Intenciones habilitadas por umbrales y no bloqueadas por enfriamiento."""
        ahora = time.time() if ahora is None else ahora
        orden = ["patrulla", "disuasion", "escalar_911"]
        habilitadas = []
        for accion in orden:
            por_nivel = nivel >= UMBRALES_NIVEL[accion]
            por_riesgo = riesgo >= UMBRALES_RIESGO[accion] > 0
            if not (por_nivel or por_riesgo):
                continue
            if ahora - self._ultimo_ejecutado.get((zona, accion), 0.0) < ENFRIAMIENTOS_S[accion]:
                continue
            habilitadas.append(accion)
        return habilitadas

    def marcar(self, zona: str, accion: str, ahora: float | None = None) -> None:
        self._ultimo_ejecutado[(zona, accion)] = time.time() if ahora is None else ahora

    def bloqueada(self, zona: str, accion: str, ahora: float | None = None) -> bool:
        ahora = time.time() if ahora is None else ahora
        return ahora - self._ultimo_ejecutado.get((zona, accion), 0.0) < ENFRIAMIENTOS_S[accion]
