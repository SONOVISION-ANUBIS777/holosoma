"""Motor de reglas del perímetro: roles, severidad, cooldowns y escalamiento 911."""

from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from typing import Any

SEVERIDADES = ("info", "low", "medium", "high", "emergency")
ROLES = ("visitor", "provider", "resident", "population", "services", "unknown_intruder")

NIVEL_POR_SEVERIDAD = {"info": 0, "low": 0, "medium": 1, "high": 2, "emergency": 2}


@dataclass
class EventoPerimetro:
    zona: str
    rol: str
    severidad: str
    confianza: float
    detalle: str
    lat: float
    lon: float
    ts: float = field(default_factory=time.time)


@dataclass
class Decision:
    audio_mode: str  # "voz" | "disuasion" | "ninguno"
    deterrence_level: int  # 0, 1 o 2
    requiere_confirmacion: bool
    ruta_llm: str  # "sociedad" | "general"
    motivo: str
    suprimido: bool = False


class MotorReglas:
    """Filtra repetidos por cooldown y decide respuesta sonora y escalamiento."""

    def __init__(self, cooldown_segundos: int | None = None) -> None:
        self.cooldown = float(
            cooldown_segundos if cooldown_segundos is not None else os.environ.get("COOLDOWN_SECONDS", "90")
        )
        self.ultimos: dict[tuple[str, str, str], float] = {}

    def evaluar(self, ev: EventoPerimetro) -> Decision:
        severidad = ev.severidad if ev.severidad in SEVERIDADES else "low"
        rol = ev.rol if ev.rol in ROLES else "unknown_intruder"

        # un intruso desconocido sube un nivel de severidad
        if rol == "unknown_intruder" and severidad in ("info", "low", "medium"):
            severidad = SEVERIDADES[SEVERIDADES.index(severidad) + 1]

        # confianza baja: solo registrar, no asustar a nadie
        if ev.confianza < 0.4:
            return Decision(
                "ninguno", 0, False, self._ruta(rol), "confianza baja (<0.4): solo bitácora", suprimido=False
            )

        # cooldown anti-disparos repetidos (emergency nunca se suprime)
        clave = (ev.zona, rol, severidad)
        ahora = time.time()
        if severidad != "emergency" and ahora - self.ultimos.get(clave, 0.0) < self.cooldown:
            return Decision("ninguno", 0, False, self._ruta(rol), "cooldown activo: evento repetido", suprimido=True)
        self.ultimos[clave] = ahora

        nivel = NIVEL_POR_SEVERIDAD[severidad]
        emergencia = severidad == "emergency"
        if emergencia:
            return Decision("disuasion", 2, True, self._ruta(rol), "emergencia: nivel 2 + confirmación humana para 911")
        if nivel == 2:
            return Decision("disuasion", 2, False, self._ruta(rol), "severidad high: disuasión fuerte")
        if nivel == 1:
            return Decision("disuasion", 1, False, self._ruta(rol), "severidad medium: disuasión moderada")
        return Decision("voz", 0, False, self._ruta(rol), "severidad low/info: solo aviso por voz")

    @staticmethod
    def _ruta(rol: str) -> str:
        """population/services/society usan la llave de la sociedad; el resto la general."""
        return "sociedad" if rol in ("population", "services") else "general"

    @staticmethod
    def de_dict(datos: dict[str, Any]) -> EventoPerimetro:
        return EventoPerimetro(
            zona=str(datos.get("zone", "desconocida")),
            rol=str(datos.get("role_context", "unknown_intruder")),
            severidad=str(datos.get("severity", "low")),
            confianza=float(datos.get("confidence", 0.0)),
            detalle=str(datos.get("detail", "")),
            lat=float(datos.get("lat", 0.0)),
            lon=float(datos.get("lon", 0.0)),
        )
