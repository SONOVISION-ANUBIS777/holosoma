"""Vigilante de cámara RTSP real: detección de movimiento por diferencia de cuadros.

Publica eventos al orquestador en /api/events. Requiere OpenCV:
    pip install opencv-python-headless
Configura RTSP_URL, ZONA_CAMARA y UMBRAL_MOVIMIENTO en .env.
"""

from __future__ import annotations

import os
import time
from datetime import datetime, timezone

import httpx

try:
    import cv2
except ImportError as exc:  # pragma: no cover
    raise SystemExit("Instala OpenCV: pip install opencv-python-headless") from exc

URL = os.environ.get("RTSP_URL", "")
ORQUESTADOR = os.environ.get("ORQUESTADOR_HTTP", "http://localhost:8080")
ZONA = os.environ.get("ZONA_CAMARA", "camara-1")
UMBRAL = float(os.environ.get("UMBRAL_MOVIMIENTO", "25.0"))
CALMA_S = float(os.environ.get("CALMA_SEGUNDOS", "30"))
GPS_LAT = float(os.environ.get("GPS_LAT", "0"))
GPS_LON = float(os.environ.get("GPS_LON", "0"))


def publicar(severidad: str, confianza: float, detalle: str) -> None:
    cuerpo = {
        "zone": ZONA,
        "role_context": "unknown_intruder",
        "severity": severidad,
        "confidence": confianza,
        "detail": detalle,
        "lat": GPS_LAT,
        "lon": GPS_LON,
    }
    try:
        r = httpx.post(f"{ORQUESTADOR}/api/events", json=cuerpo, timeout=10)
        print(f"[{datetime.now(timezone.utc):%H:%M:%S}] {detalle} -> HTTP {r.status_code}")
    except Exception as exc:
        print(f"[{datetime.now(timezone.utc):%H:%M:%S}] sin conexión con el orquestador: {exc}")


def registrarse() -> None:
    """Se presenta a la conciencia del sistema (aparece en el mapa de inmersión)."""
    try:
        httpx.post(
            f"{ORQUESTADOR}/api/nodos/registrar",
            json={
                "id": f"camara-{ZONA}",
                "tipo": "camara",
                "zona": ZONA,
                "lat": GPS_LAT,
                "lon": GPS_LON,
                "capacidades": ["vision"],
            },
            timeout=10,
        )
        print(f"[{datetime.now(timezone.utc):%H:%M:%S}] nodo camara-{ZONA} registrado en la conciencia")
    except Exception as exc:
        print(f"[{datetime.now(timezone.utc):%H:%M:%S}] sin conexión para registrar el nodo: {exc}")


def main() -> None:
    if not URL:
        raise SystemExit("Configura RTSP_URL en .env (ej: rtsp://usuario:clave@192.168.1.40:554/stream)")
    captura = cv2.VideoCapture(URL)
    if not captura.isOpened():
        raise SystemExit(f"No se pudo abrir la cámara: {URL}")

    gris_previo = None
    ultimo_envio = 0.0
    print(f"Vigilando {ZONA} ({URL}); umbral de movimiento {UMBRAL}")
    registrarse()

    while True:
        ok, cuadro = captura.read()
        if not ok:
            time.sleep(2)
            captura.release()
            captura = cv2.VideoCapture(URL)
            continue

        gris = cv2.cvtColor(cv2.resize(cuadro, (640, 360)), cv2.COLOR_BGR2GRAY)
        gris = cv2.GaussianBlur(gris, (21, 21), 0)
        if gris_previo is not None:
            diff = cv2.absdiff(gris_previo, gris)
            _, umbral = cv2.threshold(diff, 25, 255, cv2.THRESH_BINARY)
            cambio = float(umbral.mean())
            ahora = time.time()
            if cambio > UMBRAL and ahora - ultimo_envio > CALMA_S:
                ultimo_envio = ahora
                severidad = "medium" if cambio > UMBRAL * 2 else "low"
                confianza = min(0.9, 0.4 + cambio / 200.0)
                publicar(severidad, confianza, f"Movimiento en cámara (cambio={cambio:.1f})")
        gris_previo = gris


if __name__ == "__main__":
    main()
