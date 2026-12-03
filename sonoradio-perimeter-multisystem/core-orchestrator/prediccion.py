"""Predicción de riesgo de la conciencia: anticipa dónde habrá problema.

Combina tres señales reales, nada inventado:
- nivel actual de alerta de la zona (percepción en vivo),
- impulso (momentum): cuánto ha subido la alerta recientemente,
- riesgo base histórico de esa zona a esta hora (memoria aprendida).

riesgo = 0.55·nivel + 0.30·base_histórica + 0.9·impulso, acotado a 0-100.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from memoria import MemoriaPerimetro

PESO_NIVEL = 0.55
PESO_BASE = 0.30
PESO_IMPULSO = 0.90
PESO_IMPULSO_EXTRA = 0.45  # impulso fuerte (momentum alto) pesa aún más


class PredictorRiesgo:
    def riesgo_zona(self, nivel: float, impulso: float, base: float) -> float:
        impulso = max(0.0, impulso)
        peso_impulso = PESO_IMPULSO + (PESO_IMPULSO_EXTRA if impulso > 20.0 else 0.0)
        return min(100.0, PESO_NIVEL * nivel + PESO_BASE * base + peso_impulso * impulso)

    def riesgos(
        self,
        niveles: dict[str, float],
        impulsos: dict[str, float],
        memoria: MemoriaPerimetro | None,
    ) -> dict[str, float]:
        from datetime import datetime

        hora = datetime.now().hour
        salida: dict[str, float] = {}
        for zona, nivel in niveles.items():
            base = memoria.riesgo_base(zona, hora) if memoria else 0.0
            salida[zona] = round(self.riesgo_zona(nivel, impulsos.get(zona, 0.0), base), 1)
        return salida

    def explicacion(self) -> str:
        return "riesgo = 0.55·alerta + 0.30·historial(hora) + 0.9·impulso (0.45 extra si el impulso es fuerte)"
