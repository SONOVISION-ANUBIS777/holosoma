"""Memoria a largo plazo de la conciencia: perfiles reales por zona aprendidos
de la bitácora (SQLite).

Aprende de la historia verdadera del sistema: cuántos eventos ha tenido cada
zona, en qué horas del día se concentra la actividad y qué severidad domina.
Ese conocimiento alimenta la predicción de riesgo y las decisiones.
"""

from __future__ import annotations

import sqlite3
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any


def _hora_local(ts: float) -> int:
    """Hora local (0-23) de una marca de tiempo: las zonas viven en horas locales."""
    return datetime.fromtimestamp(ts, tz=datetime.now().astimezone().tzinfo).hour  # type: ignore[union-attr]


class MemoriaPerimetro:
    def __init__(self, db_ruta: Path) -> None:
        self.db_ruta = Path(db_ruta)
        self.perfiles: dict[str, dict[str, Any]] = {}
        self.ultimo_aprendizaje = 0.0
        self.eventos_aprendidos = 0

    def aprender(self) -> dict[str, Any]:
        """Reconstruye los perfiles de todas las zonas desde la bitácora real."""
        try:
            con = sqlite3.connect(self.db_ruta, timeout=30)
            con.row_factory = sqlite3.Row
            filas = con.execute("SELECT zona, severidad, ts FROM bitacora").fetchall()
            con.close()
        except sqlite3.Error as exc:
            print(f"[memoria] no pude leer la bitácora: {exc}")
            return {"zonas": 0, "eventos": 0}

        perfiles: dict[str, dict[str, Any]] = {}
        for f in filas:
            zona = f["zona"]
            p = perfiles.setdefault(
                zona,
                {
                    "eventos": 0,
                    "por_hora": [0] * 24,
                    "severidades": Counter(),
                    "ultimo_ts": 0.0,
                    "lat": None,
                    "lon": None,
                },
            )
            p["eventos"] += 1
            p["por_hora"][_hora_local(float(f["ts"]))] += 1
            p["severidades"][f["severidad"]] += 1
            p["ultimo_ts"] = max(p["ultimo_ts"], float(f["ts"]))

        for p in perfiles.values():
            p["severidad_dominante"] = p["severidades"].most_common(1)[0][0] if p["severidades"] else "info"
            del p["severidades"]

        self.perfiles = perfiles
        self.eventos_aprendidos = len(filas)
        self.ultimo_aprendizaje = datetime.now().astimezone().timestamp()
        return {"zonas": len(perfiles), "eventos": len(filas)}

    def riesgo_base(self, zona: str, hora: int | None = None) -> float:
        """0-100: qué tan activa suele ser esta zona a esta hora según su historia."""
        p = self.perfiles.get(zona)
        if not p:
            return 0.0
        hora = datetime.now().hour if hora is None else hora % 24
        maximo = max(p["por_hora"]) if p["por_hora"] else 0
        if maximo <= 0:
            return 0.0
        return 100.0 * p["por_hora"][hora] / maximo

    def perfil(self, zona: str) -> dict[str, Any]:
        p = self.perfiles.get(zona)
        if not p:
            return {"zona": zona, "conocida": False}
        horas_pico = sorted(range(24), key=lambda h: -p["por_hora"][h])[:3]
        return {
            "zona": zona,
            "conocida": True,
            "eventos": p["eventos"],
            "severidad_dominante": p["severidad_dominante"],
            "horas_pico": [h for h in horas_pico if p["por_hora"][h] > 0],
            "por_hora": p["por_hora"],
            "ultimo_ts": p["ultimo_ts"],
            "riesgo_base_ahora": round(self.riesgo_base(zona), 1),
        }

    def resumen(self) -> dict[str, Any]:
        return {
            "zonas_conocidas": len(self.perfiles),
            "eventos_aprendidos": self.eventos_aprendidos,
            "ultimo_aprendizaje": self.ultimo_aprendizaje,
        }
