"""Pruebas de los módulos cognitivos de la conciencia: memoria, predicción e intenciones.

Ejecutar:  python3 test_mente.py
"""

from __future__ import annotations

import json
import sqlite3
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
sys.path.insert(0, str(RAIZ / "core-orchestrator"))
sys.path.insert(0, str(RAIZ / "nodos"))

from enjambre import CentroEnjambre  # noqa: E402
from intenciones import EscaleraIntenciones  # noqa: E402
from memoria import MemoriaPerimetro  # noqa: E402
from prediccion import PredictorRiesgo  # noqa: E402

FALLOS: list[str] = []


def verificar(cond: bool, nombre: str) -> None:
    print(f"  {'OK  ' if cond else 'FALLO'} {nombre}")
    if not cond:
        FALLOS.append(nombre)


def ts_hora(hora: int) -> float:
    return datetime.now().replace(hour=hora % 24, minute=0, second=0, microsecond=0).timestamp()


# ---------------- 1. Memoria: aprendizaje real desde la bitácora ----------------
def pruebas_memoria() -> None:
    print("[1] Memoria: aprende perfiles reales por zona y hora")
    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "bitacora.sqlite"
        con = sqlite3.connect(db)
        con.execute("CREATE TABLE bitacora (ts REAL, zona TEXT, severidad TEXT)")
        filas = (
            [("porton", "medium", ts_hora(8))] * 5
            + [("porton", "low", ts_hora(15))]
            + [("jardin", "info", ts_hora(21))]
        )
        con.executemany("INSERT INTO bitacora (zona, severidad, ts) VALUES (?,?,?)", filas)
        con.commit()
        con.close()

        memoria = MemoriaPerimetro(db)
        resumen = memoria.aprender()
        verificar(resumen == {"zonas": 2, "eventos": 7}, "aprendió todas las zonas y eventos reales")

        perfil = memoria.perfil("porton")
        verificar(perfil["conocida"] and perfil["eventos"] == 6, "perfil de la zona con su historial")
        verificar(perfil["por_hora"][8] == 5, "histograma de horas del día correcto")
        verificar(memoria.riesgo_base("porton", 8) == 100.0, "hora pico → riesgo base 100")
        verificar(memoria.riesgo_base("porton", 20) == 0.0, "hora sin actividad → riesgo base 0")
        verificar(memoria.riesgo_base("desconocida", 8) == 0.0, "zona desconocida → riesgo base 0")
        verificar(perfil["severidad_dominante"] == "medium", "severidad dominante aprendida")
        verificar(8 in perfil["horas_pico"], "detecta sus horas pico")

        p2 = memoria.perfil("jardin")
        verificar(p2["conocida"] and p2["eventos"] == 1, "zona con poca historia también tiene perfil")
        verificar(memoria.perfil("nada")["conocida"] is False, "zona sin historia: perfil vacío honesto")


# ---------------- 2. Predicción: riesgo futuro real ----------------
def pruebas_prediccion() -> None:
    print("[2] Predicción: anticipa el riesgo combinando nivel, impulso e historia")
    p = PredictorRiesgo()
    verificar(p.riesgo_zona(0, 0, 0) == 0.0, "todo en calma → riesgo 0")
    verificar(abs(p.riesgo_zona(100, 0, 0) - 55.0) < 1e-6, "nivel alto sin impulso → riesgo moderado (55)")
    verificar(p.riesgo_zona(100, 30, 100) == 100.0, "todo alto → riesgo saturado a 100")
    subiendo = p.riesgo_zona(40, 40, 0)
    estable = p.riesgo_zona(40, 0, 0)
    verificar(subiendo > estable, "una alerta que sube rápido predice más riesgo")
    verificar(abs(subiendo - 76.0) < 1e-6, "impulso fuerte pesa extra (0.9 + 0.45)")

    riesgos = p.riesgos({"a": 50.0, "b": 10.0}, {"a": 10.0}, memoria=None)
    verificar(set(riesgos) == {"a", "b"} and riesgos["b"] == 5.5, "predice por zona con memoria ausente")


# ---------------- 3. Escalera de intenciones ----------------
def pruebas_intenciones() -> None:
    print("[3] Escalera de intenciones: umbrales y enfriamientos")
    esc = EscaleraIntenciones()
    ahora = time.time()
    verificar(esc.decidir("z", 20, 10, ahora) == [], "nada habilitado con alerta baja")
    verificar(esc.decidir("z", 40, 20, ahora) == ["patrulla"], "nivel 40 → patrulla")
    verificar(set(esc.decidir("z", 65, 30, ahora)) == {"patrulla", "disuasion"}, "nivel 65 → patrulla + disuasión")
    verificar(
        set(esc.decidir("z", 85, 85, ahora)) == {"patrulla", "disuasion", "escalar_911"},
        "nivel y riesgo altos → escalera completa",
    )
    verificar(
        esc.decidir("w", 30, 70, ahora) == ["disuasion"], "riesgo alto habilita disuasión aunque el nivel sea medio"
    )

    esc.marcar("z", "patrulla", ahora)
    verificar(esc.decidir("z", 40, 20, ahora + 1) == [], "enfriamiento bloquea repetición inmediata")
    verificar(esc.decidir("z", 40, 20, ahora + 121) == ["patrulla"], "pasado el enfriamiento vuelve a decidir")
    esc.marcar("z", "escalar_911", ahora)
    verificar(esc.bloqueada("z", "escalar_911", ahora + 100), "el 911 tiene enfriamiento largo (300 s)")
    verificar(not esc.bloqueada("z", "escalar_911", ahora + 301), "pasado 300 s el 911 vuelve a poder proponerse")


# ---------------- 4. Integración: mente completa en el orquestador ----------------
def _recibir_hasta(ws: object, tipo: str, intentos: int = 60) -> dict:
    for _ in range(intentos):
        m = json.loads(ws.receive_text())  # type: ignore[attr-defined]
        if m.get("tipo") == tipo:
            return m
    raise AssertionError(f"no llegó {tipo}")


def pruebas_integracion() -> None:
    print("[4] Mente completa: memoria → predicción → intenciones reales")
    import main as orquestador
    from fastapi.testclient import TestClient

    with tempfile.TemporaryDirectory() as tmp:
        orquestador.DB = Path(tmp) / "db.sqlite"
        orquestador.memoria.db_ruta = orquestador.DB  # la mente aprende de ESTA bitácora
        orquestador.centro_enjambre = CentroEnjambre(orquestador.DB)
        orquestador.centro_enjambre.init_db()
        orquestador.agentes_ws.clear()
        orquestador._pendientes_911.clear()

        with TestClient(orquestador.app) as cliente:
            # la conciencia despertó aprendiendo (bitácora vacía aún)
            hab = cliente.get("/api/conciencia/habilidades").json()
            verificar(
                hab["memoria"] != "no montada" and hab["prediccion"] != "no montada", "módulos montados y visibles"
            )
            verificar("escalar_911" in hab["intenciones"], "la mente describe sus propias habilidades")

            with cliente.websocket_connect("/ws/bus") as ws:
                ws.send_text(
                    json.dumps({"tipo": "agente_hola", "id": "ag-mente", "capacidades": ["eco"], "rutas": ["ws://f/1"]})
                )
                _recibir_hasta(ws, "enjambre_estado")

                # ráfaga real de eventos: alerta 79.2 + impulso 79.2 → riesgo 100
                for _ in range(4):
                    cliente.post(
                        "/api/events",
                        json={
                            "zone": "porton",
                            "role_context": "unknown_intruder",
                            "severity": "high",
                            "confidence": 0.9,
                            "detail": "intruso insistente",
                            "lat": 19.4326,
                            "lon": -99.1332,
                        },
                    )
                r = cliente.post("/api/conciencia/pensar").json()
                verificar(r["foco"] == "porton", "foco en la zona caliente")
                verificar(r["riesgos"]["porton"] >= 80.0, "riesgo previsto crítico (nivel + impulso)")
                verificar(
                    set(r["intenciones"]) == {"patrulla", "disuasion", "escalar_911"}, "escalera completa ejecutada"
                )
                verificar("911" in r["pensamiento"], "la mente piensa en voz alta que propone 911")

                # la patrulla fue real y llegó al agente por el bus
                asig = _recibir_hasta(ws, "tarea_asignada")
                verificar(asig["agente"] == "ag-mente", "patrulla asignada al agente vivo")
                _recibir_hasta(ws, "conciencia_estado")

                # el 911 propuesto existe y SIEMPRE exige confirmación humana
                pend = cliente.get("/api/911/pendientes").json()
                verificar(len(pend) == 1 and pend[0]["zona"] == "porton", "911 asistido propuesto por la mente")
                r = cliente.post(
                    "/api/911/confirm", json={"id": pend[0]["id"], "confirmado": False, "operador": "mente"}
                )
                verificar(r.json()["ok"] is True, "el operador puede descartar la propuesta de la mente")

                # enfriamientos: pensar de nuevo no repite ninguna intención
                r2 = cliente.post("/api/conciencia/pensar").json()
                verificar(r2["intenciones"] == [], "sin repetir intenciones por enfriamiento")
                verificar(len(cliente.get("/api/911/pendientes").json()) == 0, "no re-propone 911")

            # la mente aprende de la historia acumulada bajo demanda
            r = cliente.post("/api/conciencia/ensename").json()
            verificar(r["ok"] and r["eventos"] >= 4, "ensename re-aprende el historial real")

            perfil = cliente.get("/api/conciencia/perfil/porton").json()
            verificar(perfil["conocida"] and perfil["eventos"] >= 4, "perfil de zona consultable")
            verificar(
                cliente.get("/api/conciencia/perfil/inexistente").json()["conocida"] is False,
                "perfil honesto de zona desconocida",
            )


if __name__ == "__main__":
    pruebas_memoria()
    pruebas_prediccion()
    pruebas_intenciones()
    pruebas_integracion()
    print()
    if FALLOS:
        print(f"FALLOS ({len(FALLOS)}): " + ", ".join(FALLOS))
        sys.exit(1)
    print("OK: memoria, predicción e intenciones operan sobre datos 100% reales")
