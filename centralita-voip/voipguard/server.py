"""VoIPGuard centralizado.

Analiza las grabaciones de la centralita (MixMonitor), transcribe con Vosk
(offline), puntua el riesgo con el motor de reglas y publica alertas por
SQLite + WebSocket + panel web.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sqlite3
import subprocess
import tempfile
import time
import wave
from pathlib import Path

from aiohttp import web
from risk_engine import RiskEvaluation, SpanishExtortionRuleEngine
from vosk import KaldiRecognizer, Model, SetLogLevel

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("voipguard")

GRABACIONES = Path(os.environ.get("GRABACIONES_DIR", "/grabaciones"))
PROCESADAS = GRABACIONES / "procesadas"
DATA_DIR = Path(os.environ.get("DATA_DIR", "/data"))
DB_PATH = DATA_DIR / "extortion_detector.db"
MODEL_PATH = os.environ.get("VOSK_MODEL", "/opt/vosk-model/es")
PUERTO = int(os.environ.get("PUERTO", "8080"))

SetLogLevel(-1)

WEBSOCKETS: set[web.WebSocketResponse] = set()


def init_db() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    con.execute("PRAGMA journal_mode = WAL")
    con.execute("PRAGMA synchronous = NORMAL")
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS call_alerts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            package_name TEXT NOT NULL,
            caller_id TEXT,
            is_known_contact INTEGER NOT NULL DEFAULT 0,
            route_type TEXT NOT NULL DEFAULT 'UNKNOWN',
            risk_score INTEGER NOT NULL DEFAULT 0,
            risk_level TEXT NOT NULL DEFAULT 'LOW',
            matched_categories TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
            recommended_action TEXT NOT NULL DEFAULT '',
            transcript TEXT NOT NULL DEFAULT '',
            archivo TEXT NOT NULL DEFAULT ''
        )
        """
    )
    con.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_call_alerts_level_time
        ON call_alerts (risk_level, created_at DESC)
        """
    )
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS processed_files (
            archivo TEXT PRIMARY KEY,
            processed_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
        )
        """
    )
    con.commit()
    con.close()


async def _enviar_seguro(ws: web.WebSocketResponse, mensaje: str) -> bool:
    try:
        await ws.send_str(mensaje)
        return True
    except Exception:
        return False


async def broadcast(payload: dict) -> None:
    mensaje = json.dumps(payload, ensure_ascii=False)
    for ws in list(WEBSOCKETS):
        if not await _enviar_seguro(ws, mensaje):
            WEBSOCKETS.discard(ws)


def stt_transcribir(ruta_wav: Path, model: Model) -> list[tuple[int, str]]:
    """Transcribe un WAV (8 kHz de Asterisk) devolviendo (segundo, texto)."""
    with tempfile.TemporaryDirectory() as tmp:
        wav16k = Path(tmp) / "16k.wav"
        subprocess.run(
            ["sox", str(ruta_wav), "-r", "16000", "-c", "1", str(wav16k)],
            check=True,
            capture_output=True,
        )
        with wave.open(str(wav16k), "rb") as wf:
            rate = wf.getframerate()
            recognizer = KaldiRecognizer(model, rate)
            recognizer.SetWords(False)
            resultados: list[tuple[int, str]] = []
            bytes_procesados = 0
            bytes_por_segundo = rate * 2

            while True:
                datos = wf.readframes(4000)
                if len(datos) == 0:
                    break
                bytes_procesados += len(datos)
                if recognizer.AcceptWaveform(datos):
                    texto = json.loads(recognizer.Result()).get("text", "")
                    if texto:
                        segundo = bytes_procesados // bytes_por_segundo
                        resultados.append((segundo, texto))
            texto_final = json.loads(recognizer.FinalResult()).get("text", "")
            if texto_final:
                segundo = bytes_procesados // bytes_por_segundo
                resultados.append((segundo, texto_final))
            return resultados


def guardar_alerta(evaluacion: RiskEvaluation, ruta: Path, transcripcion: str, caller: str, route_type: str) -> dict:
    con = sqlite3.connect(DB_PATH)
    cursor = con.execute(
        """
        INSERT INTO call_alerts
            (package_name, caller_id, is_known_contact, route_type,
             risk_score, risk_level, matched_categories,
             recommended_action, transcript, archivo)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "centralita-asterisk",
            caller,
            0,
            route_type,
            evaluacion.score,
            evaluacion.tier,
            json.dumps(evaluacion.matched_categories),
            evaluacion.recommended_action,
            transcripcion[:4000],
            ruta.name,
        ),
    )
    alerta_id = cursor.lastrowid
    fila = con.execute("SELECT created_at FROM call_alerts WHERE id = ?", (alerta_id,)).fetchone()
    con.commit()
    con.close()

    return {
        "id": alerta_id,
        "created_at": fila[0] if fila else "",
        "caller_id": caller,
        "route_type": route_type,
        "risk_score": evaluacion.score,
        "risk_level": evaluacion.tier,
        "matched_categories": evaluacion.matched_categories,
        "recommended_action": evaluacion.recommended_action,
        "archivo": ruta.name,
        "transcript": transcripcion[:600],
    }


async def procesar_grabacion(ruta: Path, model: Model) -> None:
    log.info("Analizando %s", ruta.name)
    try:
        fragmentos = await asyncio.to_thread(stt_transcribir, ruta, model)
    except Exception as exc:
        log.error("Fallo STT de %s: %s", ruta.name, exc)
        fragmentos = []

    engine = SpanishExtortionRuleEngine(is_unknown_contact=True)
    transcripcion = ""
    for _segundo, texto in fragmentos:
        transcripcion += texto + " "
        evaluacion = engine.evaluate_chunk(texto)

    if not fragmentos:
        evaluacion = engine.evaluate_chunk("")
    route_type = "SALIDA_GSM" if "_out" in ruta.name else "ENTRADA_GSM"

    if evaluacion.is_alert_worthy:
        alerta = guardar_alerta(evaluacion, ruta, transcripcion.strip(), "Desconocido", route_type)
        await broadcast(alerta)
        log.warning(
            "ALERTA %s (%d/100) en %s: %s",
            evaluacion.tier,
            evaluacion.score,
            ruta.name,
            evaluacion.matched_categories,
        )
    else:
        log.info("Sin riesgo (%d/100) en %s", evaluacion.score, ruta.name)

    PROCESADAS.mkdir(parents=True, exist_ok=True)
    destino = PROCESADAS / ruta.name
    ruta.replace(destino)

    con = sqlite3.connect(DB_PATH)
    con.execute("INSERT OR IGNORE INTO processed_files (archivo) VALUES (?)", (ruta.name,))
    con.commit()
    con.close()


async def vigilante(model: Model) -> None:
    GRABACIONES.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    ya_procesados = {f[0] for f in con.execute("SELECT archivo FROM processed_files")}
    con.close()

    while True:
        try:
            wavs = sorted(GRABACIONES.glob("*.wav"))
            for ruta in wavs:
                if ruta.name in ya_procesados:
                    continue
                estabilidad = time.time() - ruta.stat().st_mtime
                if estabilidad < 10:
                    continue
                await procesar_grabacion(ruta, model)
                ya_procesados.add(ruta.name)
        except Exception as exc:
            log.error("Vigilante: %s", exc)
        await asyncio.sleep(5)


async def pagina_inicio(_request: web.Request) -> web.FileResponse:
    return web.FileResponse(Path(__file__).parent / "static" / "dashboard.html")


async def api_alertas(_request: web.Request) -> web.Response:
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    filas = con.execute("SELECT * FROM call_alerts ORDER BY id DESC LIMIT 100").fetchall()
    con.close()
    return web.json_response([dict(f) for f in filas])


async def canal_ws(request: web.Request) -> web.WebSocketResponse:
    ws = web.WebSocketResponse()
    await ws.prepare(request)
    WEBSOCKETS.add(ws)
    try:
        async for _msg in ws:
            pass
    finally:
        WEBSOCKETS.discard(ws)
    return ws


def crear_app() -> web.Application:
    app = web.Application()
    app.router.add_get("/", pagina_inicio)
    app.router.add_get("/api/alertas", api_alertas)
    app.router.add_get("/ws", canal_ws)
    return app


async def main() -> None:
    init_db()
    log.info("Cargando modelo Vosk desde %s ...", MODEL_PATH)
    model = Model(MODEL_PATH)
    log.info("Modelo cargado. Vigilando %s", GRABACIONES)

    corredor = web.AppRunner(crear_app())
    await corredor.setup()
    sitio = web.TCPSite(corredor, "0.0.0.0", PUERTO)  # noqa: S104 (servicio LAN de confianza)
    await sitio.start()
    log.info("Panel web: http://0.0.0.0:%d", PUERTO)

    await vigilante(model)


if __name__ == "__main__":
    asyncio.run(main())
