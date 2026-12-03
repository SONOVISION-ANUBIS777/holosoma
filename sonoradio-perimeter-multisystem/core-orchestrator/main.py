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
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "audio-deterrence"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "nodos"))

import vm_nube
from conciencia import Conciencia
from enjambre import CentroEnjambre
from intenciones import EscaleraIntenciones
from llm_router import RouterLLM
from mcp_bridge import PuenteMCP
from memoria import MemoriaPerimetro
from mixer import MezcladorZonas
from prediccion import PredictorRiesgo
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
_tareas_fondo: set[asyncio.Task] = set()
centro_enjambre = CentroEnjambre(DB)
agentes_ws: dict[str, WebSocket] = {}
conciencia = Conciencia()
memoria = MemoriaPerimetro(DB)
conciencia.montar(memoria, PredictorRiesgo(), EscaleraIntenciones())
nodos_registro: dict[str, dict] = {}


def _db() -> sqlite3.Connection:
    con = sqlite3.connect(DB, timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")  # lecturas concurrentes sin bloquear escrituras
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
        con.execute("CREATE INDEX IF NOT EXISTS idx_bitacora_zona_ts ON bitacora(zona, ts)")
        con.execute("CREATE INDEX IF NOT EXISTS idx_bitacora_ts ON bitacora(ts)")
        con.execute(
            """CREATE TABLE IF NOT EXISTS nodos_perimetro (
                id TEXT PRIMARY KEY,
                tipo TEXT NOT NULL,
                zona TEXT DEFAULT '',
                lat REAL DEFAULT 0,
                lon REAL DEFAULT 0,
                capacidades TEXT DEFAULT '[]',
                ts REAL NOT NULL
            )"""
        )


def _cargar_nodos() -> None:
    try:
        with _db() as con:
            filas = con.execute("SELECT * FROM nodos_perimetro").fetchall()
    except sqlite3.Error:
        return
    for f in filas:
        nodo = dict(f)
        try:
            nodo["capacidades"] = json.loads(nodo.get("capacidades") or "[]")
        except ValueError:
            nodo["capacidades"] = []
        nodos_registro[nodo["id"]] = nodo


async def _inicializar_mcp_seguro(nombre: str) -> None:
    try:
        await puente_mcp.inicializar(nombre)
    except Exception as exc:
        print(f"[mcp] no se pudo inicializar '{nombre}': {exc}")


async def _disuadir_desde_mente(zona: str, nivel: float) -> None:
    """Habilidad de la conciencia: disuasión real (voz + tono) en la zona."""
    texto = f"¡Atención! La conciencia del sistema detecta actividad inusual en {zona}. Retírese de inmediato."
    await mezclador.disuadir(zona, 2 if nivel >= 75 else 1, texto)
    print(f"[conciencia] disuasión directa en {zona} (alerta {nivel:.0f}%)")


async def _escalar_911_desde_mente(zona: str, nivel: float, riesgo: float) -> None:
    """Habilidad de la conciencia: proponer 911 asistido (siempre con confirmación humana)."""
    id_911 = f"911-{int(time.time() * 1000)}"
    detalle = f"la conciencia escaló por riesgo previsto {riesgo:.0f}% (alerta {nivel:.0f}%)"
    _pendientes_911[id_911] = {
        "evento": {"zone": zona, "severity": "emergency", "detail": detalle, "confidence": round(riesgo / 100, 2)},
        "ts": time.time(),
    }
    await difundir("awaiting_911", {"id": id_911, "zona": zona, "detalle": detalle})
    print(f"[conciencia] 911 asistido propuesto en {zona}: {id_911}")


async def _patrulla_automatica(zona: str, nivel: float) -> None:
    """Iniciativa propia de la conciencia: pide una patrulla real al enjambre."""
    if not centro_enjambre.agentes_vivos():
        print(f"[conciencia] patrulla deseada en {zona} ({nivel:.0f}%) pero no hay agentes vivos")
        return
    tarea = centro_enjambre.crear_tarea(
        "eco",
        {"texto": f"patrulla automática en {zona} (alerta {nivel:.0f}%) — conciencia del sistema"},
        "eco",
    )
    print(f"[conciencia] patrulla automática en {zona}: {tarea['id']}")
    await _intentar_asignar(tarea)


async def barrido_enjambre() -> None:
    """Devuelve al vuelo las tareas vencidas y difunde el estado del enjambre."""
    while True:
        await asyncio.sleep(30)
        vencidas = centro_enjambre.devolver_vencidas()
        if vencidas:
            print(f"[enjambre] {len(vencidas)} tarea(s) vencida(s) devuelta(s) a la cola")
            await difundir("enjambre_estado", centro_enjambre.estado())
            for tarea in vencidas:
                await _intentar_asignar(tarea)


async def _enviar_tarea_agente(id_agente: str, tarea: dict) -> bool:
    ws = agentes_ws.get(id_agente)
    if ws is None:
        return False
    cuerpo = json.dumps({"agente": id_agente, **tarea, "tipo": "tarea_asignada"}, ensure_ascii=False, default=str)
    return await _enviar_seguro(ws, cuerpo)


async def _intentar_asignar(tarea: dict) -> list[str]:
    """Asigna la tarea a agentes vivos con la capacidad, por orden de menor carga."""
    asignadas: list[str] = []
    if tarea["estado"] != "pendiente":
        return asignadas
    candidatos = [
        a
        for a in centro_enjambre.agentes_vivos()
        if tarea["capacidad"] in centro_enjambre.agentes.get(a, {}).get("capacidades", [])
    ]
    candidatos.sort(key=lambda a: (centro_enjambre.agentes[a].get("activas", 0), a))
    for agente in candidatos:
        tomada = centro_enjambre.tomar(tarea["id"], agente)
        if tomada and await _enviar_tarea_agente(agente, tomada):
            asignadas.append(agente)
            break
        centro_enjambre.devolver_tarea(tarea["id"])
    return asignadas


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


class TareaEntrada(BaseModel):
    tipo: str
    payload: object = None
    capacidad: str | None = None


class VMOrden(BaseModel):
    capacidades: str = "shell,http,eco"
    dots: int = 0


class NodoEntrada(BaseModel):
    id: str
    tipo: str = "camara"
    zona: str = ""
    lat: float = 0.0
    lon: float = 0.0
    capacidades: list[str] = []


@app.on_event("startup")
async def al_arrancar() -> None:
    _init_db()
    _cargar_nodos()
    memoria.aprender()  # la conciencia despierta ya sabiendo la historia del perímetro
    conciencia.conectar(difundir, _patrulla_automatica)
    conciencia.conectar_acciones(_disuadir_desde_mente, _escalar_911_desde_mente)
    for nombre in list(puente_mcp.servidores):
        await _inicializar_mcp_seguro(nombre)
    tarea_fondo = asyncio.create_task(barrido_enjambre())
    _tareas_fondo.add(tarea_fondo)
    tarea_fondo.add_done_callback(_tareas_fondo.discard)
    tarea_mente = asyncio.create_task(conciencia.correr())
    _tareas_fondo.add(tarea_mente)
    tarea_mente.add_done_callback(_tareas_fondo.discard)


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
        "gps": {"lat": float(os.environ.get("GPS_LAT", "0")), "lon": float(os.environ.get("GPS_LON", "0"))},
    }


@app.post("/api/events")
async def ingestar(ev_in: EventoEntrada) -> dict:
    ev: EventoPerimetro = MotorReglas.de_dict(ev_in.model_dump())
    await difundir("perimeter_event", ev_in.model_dump())
    decision = motor.evaluar(ev)
    await conciencia.observar(ev.zona, ev.severidad, ev.confianza)  # la mente percibe TODO, incluso lo reprimido

    # TODO lo percibido queda en la bitácora (también lo suprimido: es historia real para la memoria)
    with _db() as con:
        cur = con.execute(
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
                f"(suprimido: {decision.motivo})" if decision.suprimido else "",
                decision.motivo if decision.suprimido else "",
                "",
            ),
        )
        fila_id = cur.lastrowid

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

    # completa la fila con la decisión final (voz del locutor, ruta LLM, 911)
    with _db() as con:
        con.execute(
            "UPDATE bitacora SET mensaje_locutor = ?, ruta_llm = ?, evento_911 = ? WHERE id = ?",
            (texto_locutor, ruta_llm, id_911, fila_id),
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


@app.get("/api/zonas")
async def zonas() -> list[dict]:
    """Conocimiento de la estructura: cada zona con su historial real y ubicación media."""
    with _db() as con:
        filas = con.execute(
            """SELECT zona,
                      COUNT(*) AS total,
                      SUM(severidad = 'emergency') AS emergencias,
                      SUM(severidad = 'high') AS altos,
                      SUM(severidad = 'medium') AS medios,
                      SUM(severidad = 'low') AS bajos,
                      SUM(severidad = 'info') AS infos,
                      MAX(ts) AS ultimo_ts,
                      AVG(CASE WHEN lat != 0 OR lon != 0 THEN lat END) AS lat,
                      AVG(CASE WHEN lat != 0 OR lon != 0 THEN lon END) AS lon,
                      MAX(detalle) AS ultimo_detalle
               FROM bitacora GROUP BY zona ORDER BY total DESC"""
        ).fetchall()
    return [dict(f) for f in filas]


@app.post("/api/nodos/registrar")
async def registrar_nodo(n: NodoEntrada) -> dict:
    """Cámaras, ESP32 y otros nodos edge se dan a conocer a la conciencia del sistema."""
    registro = {
        "id": n.id,
        "tipo": n.tipo,
        "zona": n.zona,
        "lat": n.lat,
        "lon": n.lon,
        "capacidades": n.capacidades,
        "ts": time.time(),
    }
    nodos_registro[n.id] = registro
    with _db() as con:
        con.execute(
            "INSERT OR REPLACE INTO nodos_perimetro (id, tipo, zona, lat, lon, capacidades, ts) VALUES (?,?,?,?,?,?,?)",
            (n.id, n.tipo, n.zona, n.lat, n.lon, json.dumps(n.capacidades), registro["ts"]),
        )
    await difundir("nodo_registrado", registro)
    return {"ok": True, "nodo": registro}


@app.get("/api/nodos")
async def listar_nodos() -> dict:
    return {"nodos": list(nodos_registro.values())}


@app.get("/api/conciencia")
async def estado_conciencia() -> dict:
    return conciencia.estado(len(nodos_registro))


@app.post("/api/conciencia/pensar")
async def forzar_pensamiento() -> dict:
    """Fuerza un ciclo de pensamiento inmediato de la conciencia (la mente también piensa sola)."""
    await conciencia.pensar()
    estado = conciencia.estado(len(nodos_registro))
    await difundir("conciencia_estado", estado)
    return {"ok": True, **estado}


@app.get("/api/conciencia/habilidades")
async def habilidades_conciencia() -> dict:
    """Autoconocimiento: módulos, capacidades y estado de la mente del sistema."""
    return {"ok": True, **conciencia.habilidades()}


@app.get("/api/conciencia/perfil/{zona}")
async def perfil_zona(zona: str) -> dict:
    """Perfil aprendido de una zona: horas pico, severidad dominante, riesgo base."""
    return memoria.perfil(zona)


@app.post("/api/conciencia/ensename")
async def ensenar_conciencia() -> dict:
    """La conciencia re-aprende todo el historial real de la bitácora ahora mismo."""
    resumen = memoria.aprender()
    return {"ok": True, **resumen}


@app.get("/api/911/pendientes")
async def pendientes_911() -> list[dict]:
    ahora = time.time()
    vivos = [(i, p) for i, p in _pendientes_911.items() if ahora - p["ts"] < 600]
    return [
        {"id": i, "zona": p["evento"].get("zone", "?"), "detalle": p["evento"].get("detail", ""), "ts": p["ts"]}
        for i, p in vivos
    ]


# ---------------- Enjambre y VM en la nube ----------------
@app.get("/api/enjambre/estado")
async def enjambre_estado() -> dict:
    return centro_enjambre.estado()


@app.get("/api/enjambre/agentes")
async def enjambre_agentes() -> dict:
    return {"agentes": centro_enjambre.estado()["agentes"]}


@app.get("/api/enjambre/tareas")
async def enjambre_tareas() -> dict:
    return {"tareas": centro_enjambre.estado()["tareas"]}


@app.post("/api/enjambre/tareas")
async def enjambre_crear(t: TareaEntrada) -> dict:
    tarea = centro_enjambre.crear_tarea(t.tipo, t.payload, t.capacidad)
    await difundir("enjambre_estado", centro_enjambre.estado())
    await _intentar_asignar(tarea)
    return {"ok": True, "tarea": tarea}


@app.post("/api/enjambre/vm/arrancar")
async def vm_arrancar(o: VMOrden) -> dict:
    try:
        return {"ok": True, **await asyncio.to_thread(vm_nube.arrancar_agente, o.capacidades, o.dots)}
    except vm_nube.VmError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/enjambre/vm/estado")
async def vm_estado() -> dict:
    try:
        return {"ok": True, **await asyncio.to_thread(vm_nube.estado_vm)}
    except vm_nube.VmError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/enjambre/vm/apagar")
async def vm_apagar() -> dict:
    try:
        return {"ok": True, **await asyncio.to_thread(vm_nube.apagar_agente)}
    except vm_nube.VmError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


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
            elif datos.get("tipo") == "agente_hola":
                id_ag = str(datos.get("id") or "")
                if id_ag:
                    centro_enjambre.registrar_agente(
                        id_ag, list(datos.get("capacidades", [])), list(datos.get("rutas", []))
                    )
                    agentes_ws[id_ag] = ws
                    for pend in centro_enjambre.asignables(id_ag):
                        tomada = centro_enjambre.tomar(pend["id"], id_ag)
                        if tomada:
                            await _enviar_tarea_agente(id_ag, tomada)
                    await difundir("enjambre_estado", centro_enjambre.estado())
            elif datos.get("tipo") == "agente_latido":
                id_ag = str(datos.get("id") or "")
                if id_ag:
                    centro_enjambre.latido(id_ag)
                    if agentes_ws.get(id_ag) is not ws:
                        agentes_ws[id_ag] = ws
            elif datos.get("tipo") == "tarea_resultado":
                id_t = str(datos.get("id_tarea") or "")
                res = centro_enjambre.terminar(
                    id_t, str(datos.get("agente") or ""), bool(datos.get("ok")), datos.get("resultado")
                )
                if res:
                    await difundir(
                        "tarea_resultado",
                        {
                            "id_tarea": id_t,
                            "agente": datos.get("agente"),
                            "ok": datos.get("ok"),
                            "resultado": datos.get("resultado"),
                        },
                    )
                    await difundir("enjambre_estado", centro_enjambre.estado())
    except WebSocketDisconnect:
        clientes_ws.discard(ws)
    except Exception:
        clientes_ws.discard(ws)
    finally:
        for id_ag in [a for a, w in agentes_ws.items() if w is ws]:
            agentes_ws.pop(id_ag, None)
            centro_enjambre.desconectar(id_ag)
        if any(w is not ws for w in clientes_ws):
            await difundir("enjambre_estado", centro_enjambre.estado())
