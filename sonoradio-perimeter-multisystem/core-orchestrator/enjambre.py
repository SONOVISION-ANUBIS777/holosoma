"""Centro del enjambre: registro de agentes, cola de tareas y asignación real.

Los agentes (bots, dots, VM en la nube) se conectan al bus, anuncian sus
capacidades y reciben tareas acordes. Todo queda en SQLite (bitácora del
enjambre) y se difunde a las consolas en tiempo real.
"""

from __future__ import annotations

import json
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any

TAREA_TIMEOUT_S = 120.0


def _codificar(valor: Any) -> str:
    """Serializa cualquier payload/resultado a texto (JSON si es posible)."""
    if valor is None:
        return ""
    try:
        return json.dumps(valor, ensure_ascii=False)
    except (TypeError, ValueError):
        return str(valor)


def _decodificar(texto: str) -> Any:
    """Inverso de _codificar: recupera JSON o devuelve el texto tal cual."""
    if not texto:
        return ""
    try:
        return json.loads(texto)
    except (ValueError, TypeError):
        return texto


class CentroEnjambre:
    def __init__(self, db_ruta: Path) -> None:
        self.db_ruta = Path(db_ruta)
        self.agentes: dict[str, dict[str, Any]] = {}  # id -> {capacidades, rutas, ultimo_latido, activas}
        self.tareas: dict[str, dict[str, Any]] = {}  # id -> tarea
        self.init_db()
        self._cargar()

    # ---------- almacenamiento ----------
    def _con(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.db_ruta)
        con.row_factory = sqlite3.Row
        return con

    def init_db(self) -> None:
        with self._con() as con:
            con.execute(
                """CREATE TABLE IF NOT EXISTS tareas_enjambre (
                    id TEXT PRIMARY KEY,
                    ts_creacion REAL NOT NULL,
                    tipo TEXT NOT NULL,
                    capacidad TEXT,
                    payload TEXT,
                    estado TEXT NOT NULL,
                    agente TEXT DEFAULT '',
                    resultado TEXT DEFAULT '',
                    ts_asignada REAL DEFAULT 0
                )"""
            )

    def _cargar(self) -> None:
        """Recarga del disco las tareas guardadas (persistencia real entre reinicios)."""
        try:
            with self._con() as con:
                filas = con.execute("SELECT * FROM tareas_enjambre").fetchall()
        except sqlite3.Error:
            return
        for f in filas:
            fila = dict(f)
            tarea = {
                "id": fila["id"],
                "ts_creacion": fila["ts_creacion"],
                "tipo": fila["tipo"],
                "capacidad": fila["capacidad"] or fila["tipo"],
                "payload": _decodificar(fila["payload"]),
                "estado": fila["estado"],
                "agente": fila["agente"] or "",
                "resultado": _decodificar(fila["resultado"]),
                "ts_asignada": fila["ts_asignada"] or 0,
            }
            self.tareas[tarea["id"]] = tarea

    def _guardar(self, tarea: dict[str, Any]) -> None:
        with self._con() as con:
            con.execute(
                "INSERT OR REPLACE INTO tareas_enjambre"
                " (id, ts_creacion, tipo, capacidad, payload, estado, agente, resultado, ts_asignada)"
                " VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    tarea["id"],
                    tarea["ts_creacion"],
                    tarea["tipo"],
                    tarea.get("capacidad", ""),
                    _codificar(tarea.get("payload")),
                    tarea["estado"],
                    tarea.get("agente", ""),
                    _codificar(tarea.get("resultado")),
                    tarea.get("ts_asignada", 0),
                ),
            )

    # ---------- agentes ----------
    def registrar_agente(self, id_agente: str, capacidades: list[str], rutas: list[str]) -> None:
        previo = self.agentes.get(id_agente, {})
        self.agentes[id_agente] = {
            "capacidades": capacidades,
            "rutas": rutas,
            "ultimo_latido": time.time(),
            "activas": int(previo.get("activas", 0)),
        }

    def latido(self, id_agente: str) -> None:
        if id_agente in self.agentes:
            self.agentes[id_agente]["ultimo_latido"] = time.time()

    def desconectar(self, id_agente: str) -> None:
        self.agentes.pop(id_agente, None)

    def agentes_vivos(self, margen_s: float = 60.0) -> list[str]:
        ahora = time.time()
        return [a for a, d in self.agentes.items() if ahora - d["ultimo_latido"] <= margen_s]

    # ---------- tareas ----------
    def crear_tarea(self, tipo: str, payload: Any, capacidad: str | None = None) -> dict[str, Any]:
        tarea = {
            "id": f"t-{uuid.uuid4().hex[:10]}",
            "ts_creacion": time.time(),
            "tipo": tipo,
            "capacidad": capacidad or tipo,
            "payload": payload,
            "estado": "pendiente",
            "agente": "",
            "resultado": "",
        }
        self.tareas[tarea["id"]] = tarea
        self._guardar(tarea)
        return tarea

    def asignables(self, id_agente: str) -> list[dict[str, Any]]:
        """Tareas pendientes que este agente puede ejecutar (por capacidad)."""
        caps = set(self.agentes.get(id_agente, {}).get("capacidades", []))
        salida = [t for t in self.tareas.values() if t["estado"] == "pendiente" and t["capacidad"] in caps]
        salida.sort(key=lambda t: t["ts_creacion"])
        return salida

    def tomar(self, id_tarea: str, id_agente: str) -> dict[str, Any] | None:
        tarea = self.tareas.get(id_tarea)
        if not tarea or tarea["estado"] != "pendiente":
            return None
        tarea["estado"] = "asignada"
        tarea["agente"] = id_agente
        tarea["ts_asignada"] = time.time()
        if id_agente in self.agentes:
            self.agentes[id_agente]["activas"] = int(self.agentes[id_agente].get("activas", 0)) + 1
        self._guardar(tarea)
        return tarea

    def terminar(self, id_tarea: str, id_agente: str, ok: bool, resultado: Any) -> dict[str, Any] | None:
        tarea = self.tareas.get(id_tarea)
        if not tarea:
            return None
        tarea["estado"] = "hecha" if ok else "fallida"
        tarea["agente"] = id_agente
        tarea["resultado"] = resultado
        if id_agente in self.agentes:
            self.agentes[id_agente]["activas"] = max(0, int(self.agentes[id_agente].get("activas", 0)) - 1)
        self._guardar(tarea)
        return tarea

    def devolver_tarea(self, id_tarea: str) -> None:
        """Regresa una tarea asignada a la cola (p. ej. el agente se cayó)."""
        tarea = self.tareas.get(id_tarea)
        if tarea and tarea["estado"] == "asignada":
            agente = tarea.get("agente", "")
            if agente in self.agentes:
                self.agentes[agente]["activas"] = max(0, int(self.agentes[agente].get("activas", 0)) - 1)
            tarea["estado"] = "pendiente"
            tarea["agente"] = ""
            self._guardar(tarea)

    def devolver_vencidas(self) -> list[dict[str, Any]]:
        """Tareas asignadas sin respuesta en TAREA_TIMEOUT_S vuelven a pendiente."""
        ahora = time.time()
        devueltas = []
        for tarea in self.tareas.values():
            if tarea["estado"] == "asignada" and ahora - tarea.get("ts_asignada", ahora) > TAREA_TIMEOUT_S:
                agente = tarea.get("agente", "")
                if agente in self.agentes:
                    self.agentes[agente]["activas"] = max(0, int(self.agentes[agente].get("activas", 0)) - 1)
                tarea["estado"] = "pendiente"
                tarea["agente"] = ""
                tarea["motivo_vencida"] = f"sin respuesta en {TAREA_TIMEOUT_S:.0f}s"
                self._guardar(tarea)
                devueltas.append(tarea)
        return devueltas

    # ---------- estado ----------
    def estado(self) -> dict[str, Any]:
        return {
            "agentes": [{"id": a, **d, "vivo": a in self.agentes_vivos()} for a, d in self.agentes.items()],
            "tareas": sorted(self.tareas.values(), key=lambda t: t["ts_creacion"], reverse=True)[:50],
        }
