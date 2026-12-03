"""Pruebas de la Conciencia del Sistema Inteligente.

Ejecutar:  python3 test_conciencia.py
"""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
sys.path.insert(0, str(RAIZ / "core-orchestrator"))
sys.path.insert(0, str(RAIZ / "nodos"))

from conciencia import Conciencia  # noqa: E402
from enjambre import CentroEnjambre  # noqa: E402

FALLOS: list[str] = []


def verificar(cond: bool, nombre: str) -> None:
    print(f"  {'OK  ' if cond else 'FALLO'} {nombre}")
    if not cond:
        FALLOS.append(nombre)


# ---------------- 1. Percepción y pensamiento (unitario) ----------------
def pruebas_unitarias() -> None:
    print("[1] Conciencia: percepción, enfoque e iniciativa")
    mente = Conciencia()
    patrullas: list[tuple[str, float]] = []

    async def al_estado(_tipo: str, _estado: dict) -> None:
        return None

    async def al_patrulla(zona: str, nivel: float) -> None:
        patrullas.append((zona, nivel))

    async def escenario() -> None:
        mente.conectar(al_estado, al_patrulla)

        await mente.observar("porton", "low", 0.8)
        verificar(abs(mente.niveles["porton"] - 4.0) < 0.01, "low sube el nivel según su peso")

        await mente.observar("ventana", "emergency", 0.9)
        mente.foco, mente.nivel_global = mente._elegir_foco()
        verificar(mente.foco == "ventana", "el foco es la zona con más alerta")

        await mente.observar("porton", "high", 0.9)
        await mente.observar("porton", "high", 0.9)  # 4 + 19.8 + 19.8 = 43.6
        await mente.pensar()
        verificar(
            len(patrullas) == 1 and patrullas[0][0] == "porton", "iniciativa: patrulla automática al cruzar el umbral"
        )
        verificar("patrulla" in mente.pensamiento, "la conciencia piensa en voz alta sobre la patrulla")

        # sin enfriamiento suficiente no repite la patrulla
        await mente.observar("porton", "high", 1.0)
        await mente.pensar()
        verificar(len(patrullas) == 1, "no repite patrulla de la misma zona sin enfriarse")

        # el enfriamiento de la calma
        mente.niveles = {z: n for z, n in mente.niveles.items()}
        antes = dict(mente.niveles)
        mente._decaer()
        verificar(all(mente.niveles[z] < antes[z] for z in antes), "la calma enfría la alerta con el tiempo")

        # zona sin alertas: pensamiento de calma
        mente.niveles = {}
        await mente.pensar()
        verificar(mente.foco == "" and "calma" in mente.pensamiento, "sin alertas, la mente está en calma")

    asyncio.run(escenario())


# ---------------- 2. Integración: conciencia + orquestador + enjambre ----------------
def pruebas_integracion() -> None:
    print("[2] Conciencia integrada al orquestador (eventos → foco → patrulla real)")
    import main as orquestador
    from fastapi.testclient import TestClient

    with tempfile.TemporaryDirectory() as tmp:
        orquestador.DB = Path(tmp) / "db.sqlite"
        orquestador.centro_enjambre = CentroEnjambre(orquestador.DB)
        orquestador.centro_enjambre.init_db()
        orquestador.agentes_ws.clear()
        orquestador._pendientes_911.clear()
        orquestador.conciencia = Conciencia(intervalo_s=1000)  # el bucle no compite con la prueba
        orquestador.conciencia.conectar(orquestador.difundir, orquestador._patrulla_automatica)

        def recibir_hasta(ws: object, tipo: str, intentos: int = 40) -> dict:
            for _ in range(intentos):
                m = json.loads(ws.receive_text())  # type: ignore[attr-defined]
                if m.get("tipo") == tipo:
                    return m
            raise AssertionError(f"no llegó {tipo}")

        with TestClient(orquestador.app) as cliente:
            with cliente.websocket_connect("/ws/bus") as ws:
                # agente vivo con capacidad de patrulla (eco), conectado por el bus real
                ws.send_text(
                    json.dumps(
                        {"tipo": "agente_hola", "id": "ag-patrulla", "capacidades": ["eco"], "rutas": ["ws://f/1"]}
                    )
                )
                recibir_hasta(ws, "enjambre_estado")

                # nodos edge se registran (cámara y ESP32)
                r = cliente.post(
                    "/api/nodos/registrar",
                    json={
                        "id": "camara-porton",
                        "tipo": "camara",
                        "zona": "porton",
                        "lat": 19.4326,
                        "lon": -99.1332,
                        "capacidades": ["vision"],
                    },
                )
                verificar(r.json()["ok"] is True, "cámara registrada en la conciencia")
                cliente.post(
                    "/api/nodos/registrar",
                    json={"id": "esp32-porton", "tipo": "esp32", "zona": "porton", "lat": 19.4327, "lon": -99.1333},
                )
                nodos = cliente.get("/api/nodos").json()["nodos"]
                verificar(
                    {n["id"] for n in nodos} == {"camara-porton", "esp32-porton"}, "/api/nodos lista los nodos edge"
                )

                # eventos reales suben la alerta hasta la iniciativa propia
                for _ in range(3):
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
                mente = orquestador.conciencia
                verificar(mente.niveles.get("porton", 0.0) >= 35.0, "nivel de alerta por encima del umbral de patrulla")

                # un ciclo de pensamiento (también ocurre solo cada intervalo) dispara la patrulla
                r = cliente.post("/api/conciencia/pensar")
                verificar(r.json()["foco"] == "porton", "la conciencia enfoca la zona más caliente")
                verificar("patrulla" in r.json()["pensamiento"], "pensamiento de la conciencia pide patrulla")

                # el agente recibe la patrulla por el bus y la mente lo piensa en voz alta
                asig = recibir_hasta(ws, "tarea_asignada")
                verificar(
                    "patrulla automática" in json.dumps(asig.get("payload", {}), ensure_ascii=False),
                    "patrulla real asignada por el bus",
                )
                recibir_hasta(ws, "conciencia_estado")

                est = cliente.get("/api/conciencia").json()
                verificar(est["foco"] == "porton" and est["nodos"] == 2, "/api/conciencia refleja la mente del sistema")

                tareas = cliente.get("/api/enjambre/tareas").json()["tareas"]
                patrullas = [
                    t for t in tareas if "patrulla automática" in json.dumps(t.get("payload", {}), ensure_ascii=False)
                ]
                verificar(
                    bool(patrullas) and patrullas[0]["agente"] == "ag-patrulla",
                    "tarea de patrulla registrada en el enjambre",
                )

            # persistencia del registro de nodos entre reinicios
            orquestador.nodos_registro.clear()
            orquestador._cargar_nodos()
            verificar("camara-porton" in orquestador.nodos_registro, "nodos persisten en sqlite tras reabrir")


if __name__ == "__main__":
    pruebas_unitarias()
    pruebas_integracion()
    print()
    if FALLOS:
        print(f"FALLOS ({len(FALLOS)}): " + ", ".join(FALLOS))
        sys.exit(1)
    print("OK: la conciencia del sistema percibe, enfoca, piensa y actúa")
