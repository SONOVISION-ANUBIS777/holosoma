"""Orquestador central de SonoRadio Perimeter Multisystem.

Bus en tiempo real (WebSocket), ingesta de eventos, reglas, razonamiento LLM,
bitácora SQLite, escalamiento 911 asistido y puente MCP expuesto por REST.

Levantar:  uvicorn main:app --host 0.0.0.0 --port 8080
"""

from __future__ import annotations

import asyncio
import json
import os
import sqlite3
import sys
import time
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from pydantic import BaseModel

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "audio-deterrence"))

from llm_router import RouterLLM
from mcp_bridge import PuenteMCP
from mixer import MezcladorZonas
from rules_engine import EventoPerimetro, MotorReglas

load_dotenv(Path(__file__).resolve().parent.parent / ".env")
load_dotenv()  # también acepta variables directas de entorno

DB = Path(os.environ.get("DB_SQLITE", Path(__file__).parent / "db.sqlite"))
app = FastAPI(title="SonoRadio Perimeter Orchestrator", version="1.0.0")

motor = MotorReglas()
router_llm = RouterLLM()
mezclador = MezcladorZonas()
puente_mcp = PuenteMCP()
clientes_ws: set[WebSocket] = set()
_pendientes_911: dict[str, dict] = {}
_tareas_ingesta: set[asyncio.Task] = set()


def _db() -> sqlite3.Connection:
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    return con


def _init_db() -> None:
    with _db() as con:
        con.execute(
            """CREATE TABLE IF NOT EXISTS bitacora (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts REAL NOT NULL,
                zona TEXT NOT NULL,
                rol TEXT NOT NULL,
                severidad TEXT NOT NULL,
                confianza REAL NOT NULL,
                detalle TEXT,
                lat REAL, lon REAL,
                audio_mode TEXT, deterrence_level INTEGER,
                mensaje_locutor TEXT, ruta_llm TEXT,
                evento_911 TEXT DEFAULT ''
            )"""
        )


async def _inicializar_mcp_seguro(nombre: str) -> None:
    try:
        await puente_mcp.inicializar(nombre)
    except Exception as exc:
        print(f"[mcp] no se pudo inicializar '{nombre}': {exc}")


async def _enviar_seguro(ws: WebSocket, mensaje: str) -> bool:
    try:
        await ws.send_text(mensaje)
        return True
    except Exception:
        return False


async def difundir(tipo: str, payload: dict) -> None:
    mensaje = json.dumps({"tipo": tipo, **payload}, ensure_ascii=False)
    for ws in list(clientes_ws):
        if not await _enviar_seguro(ws, mensaje):
            clientes_ws.discard(ws)


class EventoEntrada(BaseModel):
    zone: str
    role_context: str = "unknown_intruder"
    severity: str = "low"
    confidence: float = 0.5
    detail: str = ""
    lat: float = 0.0
    lon: float = 0.0


class Confirmacion911(BaseModel):
    id: str
    confirmado: bool
    operador: str = "consola"


class PeticionMCPCall(BaseModel):
    servidor: str
    herramienta: str
    argumentos: dict = {}


@app.on_event("startup")
async def al_arrancar() -> None:
    _init_db()
    for nombre in list(puente_mcp.servidores):
        await _inicializar_mcp_seguro(nombre)


@app.on_event("shutdown")
async def al_apagar() -> None:
    await puente_mcp.cerrar_todos()


@app.get("/health")
async def salud() -> dict:
    return {
        "estado": "ok",
        "clientes_ws": len(clientes_ws),
        "mcp": list(puente_mcp.servidores),
        "pendientes_911": len(_pendientes_911),
    }


@app.post("/api/events")
async def ingestar(ev_in: EventoEntrada) -> dict:
    ev: EventoPerimetro = MotorReglas.de_dict(ev_in.model_dump())
    await difundir("perimeter_event", ev_in.model_dump())
    decision = motor.evaluar(ev)

    if decision.suprimido:
        return {"suprimido": True, "motivo": decision.motivo}

    texto_locutor = ""
    ruta_llm = ""
    if decision.audio_mode != "ninguno":
        razon = await router_llm.razonar(ev, decision)
        texto_locutor = razon["texto"]
        ruta_llm = f"{razon['ruta']} ({razon['motivo']})"
        if decision.audio_mode == "voz":
            await mezclador.decir(ev.zona, texto_locutor)
        else:
            await mezclador.disuadir(ev.zona, decision.deterrence_level, texto_locutor)

    id_911 = ""
    if decision.requiere_confirmacion:
        id_911 = f"911-{int(time.time() * 1000)}"
        _pendientes_911[id_911] = {"evento": ev_in.model_dump(), "ts": time.time()}

    with _db() as con:
        con.execute(
            "INSERT INTO bitacora (ts, zona, rol, severidad, confianza, detalle, lat, lon,"
            " audio_mode, deterrence_level, mensaje_locutor, ruta_llm, evento_911)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                ev.ts,
                ev.zona,
                ev.rol,
                ev.severidad,
                ev.confianza,
                ev.detalle,
                ev.lat,
                ev.lon,
                decision.audio_mode,
                decision.deterrence_level,
                texto_locutor,
                ruta_llm,
                id_911,
            ),
        )

    despacho = {
        "zone": ev.zona,
        "role_context": ev.rol,
        "severity": ev.severidad,
        "audio_mode": decision.audio_mode,
        "deterrence_level": decision.deterrence_level,
        "mensaje": texto_locutor,
        "ruta_llm": ruta_llm,
        "motivo": decision.motivo,
    }
    await difundir("action_dispatch", despacho)
    if id_911:
        await difundir("awaiting_911", {"id": id_911, "zona": ev.zona, "detalle": ev.detalle})
    return {"suprimido": False, "despacho": despacho, "id_911": id_911 or None}


@app.post("/api/911/confirm")
async def confirmar_911(conf: Confirmacion911) -> dict:
    pendiente = _pendientes_911.pop(conf.id, None)
    if pendiente is None:
        return {"ok": False, "error": "id desconocido o ya confirmado"}
    if not conf.confirmado:
        return {"ok": True, "emitido": False, "motivo": "operador descartó el escalamiento"}
    await difundir("emergency_911_assisted", {**pendiente["evento"], "operador": conf.operador, "id": conf.id})
    with _db() as con:
        con.execute("UPDATE bitacora SET evento_911 = ? WHERE evento_911 = ?", (f"confirmado:{conf.operador}", conf.id))
    return {"ok": True, "emitido": True}


@app.get("/api/bitacora")
async def bitacora(limite: int = 50) -> list[dict]:
    with _db() as con:
        filas = con.execute("SELECT * FROM bitacora ORDER BY id DESC LIMIT ?", (max(1, min(500, limite)),)).fetchall()
    return [dict(f) for f in filas]


# ---------------- MCP por REST ----------------
@app.get("/api/mcp/tools/{nombre}")
async def mcp_herramientas(nombre: str) -> dict:
    try:
        return {"ok": True, "herramientas": await puente_mcp.listar_herramientas(nombre)}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


@app.post("/api/mcp/call")
async def mcp_llamar(p: PeticionMCPCall) -> dict:
    try:
        resultado = await puente_mcp.llamar(p.servidor, p.herramienta, p.argumentos)
        return {"ok": True, "resultado": resultado}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


# ---------------- Bus WebSocket ----------------
@app.websocket("/ws/bus")
async def bus(ws: WebSocket) -> None:
    await ws.accept()
    clientes_ws.add(ws)
    try:
        while True:
            bruto = await ws.receive_text()
            try:
                datos = json.loads(bruto)
            except Exception as exc:
                print(f"[bus] mensaje no-JSON ignorado: {exc}")
                continue
            if datos.get("tipo") == "perimeter_event":
                ev_in = EventoEntrada(**{k: v for k, v in datos.items() if k in EventoEntrada.model_fields})
                tarea = asyncio.create_task(ingestar(ev_in))
                _tareas_ingesta.add(tarea)
                tarea.add_done_callback(_tareas_ingesta.discard)
    except WebSocketDisconnect:
        clientes_ws.discard(ws)
    except Exception:
        clientes_ws.discard(ws)
