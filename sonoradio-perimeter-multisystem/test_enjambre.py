"""Pruebas del enjambre: centro de tareas, integración WS con el orquestador y malla multi-ruta.

Ejecutar:  python3 test_enjambre.py
"""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
sys.path.insert(0, str(RAIZ / "core-orchestrator"))
sys.path.insert(0, str(RAIZ / "nodos"))

from enjambre import CentroEnjambre  # noqa: E402

FALLOS: list[str] = []


def verificar(cond: bool, nombre: str) -> None:
    print(f"  {'OK  ' if cond else 'FALLO'} {nombre}")
    if not cond:
        FALLOS.append(nombre)


# ---------------- 1. CentroEnjambre (unitario) ----------------
def pruebas_centro() -> None:
    print("[1] CentroEnjambre")
    with tempfile.TemporaryDirectory() as tmp:
        centro = CentroEnjambre(Path(tmp) / "tareas.sqlite")
        centro.init_db()

        centro.registrar_agente("a1", ["shell", "http"], ["ws://x/1"])
        centro.latido("a1")
        verificar("a1" in centro.agentes_vivos(), "agente vivo tras latido")
        verificar(centro.agentes["a1"]["capacidades"] == ["shell", "http"], "capacidades registradas")

        centro.desconectar("a1")
        verificar("a1" not in centro.agentes, "desconectar elimina al agente del registro")
        verificar(centro.agentes_vivos() == [], "agente caído no está vivo")

        t1 = centro.crear_tarea("shell", {"comando": "echo hola"}, "shell")
        verificar(t1["estado"] == "pendiente", "tarea creada pendiente")
        verificar(centro.asignables("a1") == [], "sin agente registrado, asignables vacío")

        centro.registrar_agente("a1", ["shell", "http"], ["ws://x/1"])
        centro.latido("a1")
        verificar(len(centro.asignables("a1")) == 1, "tarea asignable para agente con la capacidad")

        tomada = centro.tomar(t1["id"], "a1")
        assert tomada is not None
        verificar(tomada["estado"] == "asignada" and tomada["agente"] == "a1", "tomar marca asignada")
        verificar(centro.tomar(t1["id"], "a1") is None, "no se puede tomar dos veces")

        res = centro.terminar(t1["id"], "a1", True, "salida hola")
        assert res is not None
        verificar(res["estado"] == "hecha", "terminar ok -> hecha")
        verificar(centro.agentes["a1"]["activas"] == 0, "carga del agente vuelve a 0")

        # vencimiento: tarea asignada con ts_asignada viejo vuelve a pendiente
        t2 = centro.crear_tarea("shell", {"comando": "ls"}, "shell")
        tomada2 = centro.tomar(t2["id"], "a1")
        assert tomada2 is not None
        centro.tareas[t2["id"]]["ts_asignada"] = time.time() - 999
        vencidas = centro.devolver_vencidas()
        verificar(len(vencidas) == 1 and vencidas[0]["id"] == t2["id"], "devolver_vencidas regresa tarea vieja")
        verificar(centro.tareas[t2["id"]]["estado"] == "pendiente", "tarea vencida queda pendiente")

        # persistencia: reabrir la BD conserva tareas
        centro2 = CentroEnjambre(Path(tmp) / "tareas.sqlite")
        centro2.init_db()
        verificar(len(centro2.tareas) == 2, "tareas persisten en sqlite tras reabrir")

        est = centro.estado()
        verificar(any(a["id"] == "a1" for a in est["agentes"]), "estado() lista agentes")
        verificar(len(est["tareas"]) == 2, "estado() lista tareas")


# ---------------- 2. Integración WS + REST con el orquestador ----------------
def _recibir_hasta(ws: object, tipo: str, intentos: int = 10) -> dict:
    import json as _json

    for _ in range(intentos):
        m = _json.loads(ws.receive_text())  # type: ignore[attr-defined]
        if m.get("tipo") == tipo:
            return m
    raise AssertionError(f"no llegó {tipo}")


def pruebas_integracion() -> None:
    print("[2] Integración orquestador (WS agente + REST)")
    import main as orquestador
    from fastapi.testclient import TestClient

    with tempfile.TemporaryDirectory() as tmp:
        orquestador.DB = Path(tmp) / "db.sqlite"
        orquestador.centro_enjambre = CentroEnjambre(orquestador.DB)
        orquestador.centro_enjambre.init_db()
        orquestador.agentes_ws.clear()

        with TestClient(orquestador.app) as cliente:
            with cliente.websocket_connect("/ws/bus") as ws:
                ws.send_text(
                    json.dumps(
                        {
                            "tipo": "agente_hola",
                            "id": "ag-test",
                            "capacidades": ["eco", "shell"],
                            "rutas": ["ws://fake/1"],
                        }
                    )
                )
                saludo = _recibir_hasta(ws, "enjambre_estado")
                vivos = [a for a in saludo["agentes"] if a["id"] == "ag-test"]
                verificar(bool(vivos) and vivos[0]["vivo"], "agente registrado y vivo")

                # crear tarea por REST con capacidad eco
                r = cliente.post(
                    "/api/enjambre/tareas", json={"tipo": "eco", "payload": {"texto": "ping"}, "capacidad": "eco"}
                )
                assert r.status_code == 200, r.text
                id_tarea = r.json()["tarea"]["id"]

                asig = _recibir_hasta(ws, "tarea_asignada")
                verificar(asig["id"] == id_tarea, "agente recibe tarea_asignada")

                # el agente reporta el resultado
                ws.send_text(
                    json.dumps(
                        {
                            "tipo": "tarea_resultado",
                            "id_tarea": id_tarea,
                            "agente": "ag-test",
                            "ok": True,
                            "resultado": "eco: ping",
                        }
                    )
                )
                fin = _recibir_hasta(ws, "tarea_resultado")
                verificar(fin["ok"] is True, "tarea_resultado difundido")

            r = cliente.get("/api/enjambre/tareas")
            tareas = {t["id"]: t for t in r.json()["tareas"]}
            verificar(tareas[id_tarea]["estado"] == "hecha", "tarea queda hecha en /api/enjambre/tareas")

            r = cliente.get("/api/enjambre/agentes")
            agentes = r.json()["agentes"]
            verificar(agentes == [], "agente desconectado sale del registro")

            # tarea sin agentes disponibles: queda pendiente
            r = cliente.post(
                "/api/enjambre/tareas", json={"tipo": "shell", "payload": {"comando": "ls"}, "capacidad": "shell"}
            )
            verificar(r.json()["tarea"]["estado"] == "pendiente", "tarea sin agentes queda pendiente")

            # endpoints VM sin configurar -> error controlado (400), no 500
            r = cliente.post("/api/enjambre/vm/arrancar", json={"capacidades": "shell", "dots": 0})
            verificar(r.status_code == 400, "vm/arrancar sin .env devuelve 400 controlado")


# ---------------- 3. Panel de inmersión: conocimiento de zonas + 911 pendientes ----------------
def pruebas_inmersion() -> None:
    print("[3] Panel de inmersión (/api/zonas + /api/911/pendientes)")
    import main as orquestador
    from fastapi.testclient import TestClient
    from rules_engine import MotorReglas

    with tempfile.TemporaryDirectory() as tmp:
        orquestador.DB = Path(tmp) / "db.sqlite"
        orquestador.centro_enjambre = CentroEnjambre(orquestador.DB)
        orquestador.centro_enjambre.init_db()
        orquestador.agentes_ws.clear()
        orquestador._pendientes_911.clear()
        orquestador.motor = MotorReglas()  # cooldowns limpios

        with TestClient(orquestador.app) as cliente:
            cliente.post(
                "/api/events",
                json={
                    "zone": "porton",
                    "role_context": "unknown_intruder",
                    "severity": "medium",
                    "confidence": 0.9,
                    "detail": "movimiento",
                    "lat": 19.4326,
                    "lon": -99.1332,
                },
            )
            cliente.post(
                "/api/events",
                json={
                    "zone": "porton",
                    "role_context": "visitor",
                    "severity": "low",
                    "confidence": 0.8,
                    "detail": "sombra",
                },
            )
            r = cliente.post(
                "/api/events",
                json={
                    "zone": "patio",
                    "role_context": "visitor",
                    "severity": "emergency",
                    "confidence": 0.99,
                    "detail": "persona herida",
                    "lat": 19.4328,
                    "lon": -99.1331,
                },
            )
            id_911 = r.json().get("id_911")
            verificar(bool(id_911), "evento emergency genera 911 asistido")

            zonas = {z["zona"]: z for z in cliente.get("/api/zonas").json()}
            verificar(zonas["porton"]["total"] == 2, "/api/zonas agrega el historial real de la zona")
            verificar(abs(zonas["porton"]["lat"] - 19.4326) < 0.001, "posición media de la zona disponible")

            pend = cliente.get("/api/911/pendientes").json()
            verificar(len(pend) == 1 and pend[0]["zona"] == "patio", "911 pendiente visible para el panel")
            r = cliente.post("/api/911/confirm", json={"id": id_911, "confirmado": True, "operador": "mapa"})
            verificar(r.json().get("emitido") is True, "confirmación desde el panel emite el 911")
            verificar(cliente.get("/api/911/pendientes").json() == [], "confirmado sale de pendientes")


# ---------------- 4. Malla multi-ruta (rotación + buzón) ----------------
def pruebas_malla() -> None:
    print("[4] Malla multi-ruta (ConexionPersistente)")
    from malla import ConexionPersistente

    malas = [f"ws://127.0.0.1:{puerto}/ws/bus" for puerto in (1, 2, 3)]  # puertos imposibles
    observado: dict = {}

    async def escenario() -> None:
        malla = ConexionPersistente("nodo-test", malas, lambda _m: None)
        malla.retraso_base = 0.01
        malla.retraso_max = 0.05
        tarea = asyncio.create_task(malla.correr())
        await asyncio.sleep(0.3)
        await malla.enviar({"tipo": "perimeter_event", "zone": "porton", "severity": "medium"})
        observado["reconexiones"] = malla.reconexiones
        observado["indice"] = malla.indice_ruta
        observado["buzon"] = list(malla.buzon)
        tarea.cancel()
        try:
            await tarea
        except asyncio.CancelledError:
            pass

    asyncio.run(escenario())
    verificar(observado["reconexiones"] >= 1, "la malla reconecta sin rendirse")
    verificar(observado["indice"] >= 1, "la malla rota entre rutas alternativas al fallar")
    verificar(len(observado["buzon"]) == 1, "buzón guarda el evento mientras no hay conexión")


if __name__ == "__main__":
    pruebas_centro()
    pruebas_integracion()
    pruebas_inmersion()
    pruebas_malla()
    print()
    if FALLOS:
        print(f"FALLOS ({len(FALLOS)}): " + ", ".join(FALLOS))
        sys.exit(1)
    print("OK: todas las pruebas del enjambre y la malla pasan")
