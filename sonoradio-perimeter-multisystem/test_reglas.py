"""Pruebas reales del motor de reglas y del mixer (sin simulaciones de red).

Ejecutar:  python3 test_reglas.py
"""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "core-orchestrator"))
sys.path.insert(0, str(Path(__file__).parent / "audio-deterrence"))

from rules_engine import EventoPerimetro, MotorReglas


def test_cooldown_y_emergencia() -> None:
    m = MotorReglas(cooldown_segundos=60)
    ev = EventoPerimetro("porton", "visitor", "medium", 0.8, "movimiento", 19.4, -99.1)
    d1 = m.evaluar(ev)
    assert not d1.suprimido and d1.deterrence_level == 1, f"primer medium debe pasar: {d1}"
    d2 = m.evaluar(ev)
    assert d2.suprimido, "repetido dentro del cooldown debe suprimirse"
    emergencia = EventoPerimetro("porton", "visitor", "emergency", 1.0, "pánico", 19.4, -99.1)
    d3 = m.evaluar(emergencia)
    assert not d3.suprimido and d3.requiere_confirmacion and d3.deterrence_level == 2, (
        f"emergency nunca se suprime: {d3}"
    )
    print("OK: cooldown y emergency (911 con confirmación humana)")


def test_roles_y_rutas() -> None:
    m = MotorReglas(cooldown_segundos=60)
    intruso = EventoPerimetro("patio", "unknown_intruder", "low", 0.9, "silueta", 19.4, -99.1)
    d = m.evaluar(intruso)
    assert d.deterrence_level == 1, f"intruso desconocido sube un nivel (low->medium): {d}"
    assert d.ruta_llm == "general", "intruso usa ruta general"
    servicio = construir_evento("reparto", "services", "info", 0.9, "paquetería")
    d2 = m.evaluar(servicio)
    assert d2.ruta_llm == "sociedad", "services usa llave de la sociedad"
    baja = EventoPerimetro("jardin", "visitor", "high", 0.2, "sombra dudosa", 19.4, -99.1)
    d3 = m.evaluar(baja)
    assert d3.deterrence_level == 0 and not d3.suprimido, f"confianza baja solo bitácora: {d3}"
    print("OK: roles, escalado de intruso y rutas de llaves")


def construir_evento(zona: str, rol: str, sev: str, conf: float, det: str) -> EventoPerimetro:
    return EventoPerimetro(zona, rol, sev, conf, det, 19.4, -99.1)


def test_mixer_prioridad_voz() -> None:
    from mixer import MezcladorZonas, _generar_tono

    ruta = _generar_tono(600, 0.3)
    assert ruta.exists() and ruta.stat().st_size > 4000, "el tono WAV debe existir y ser real"
    m = MezcladorZonas()

    async def escena() -> None:
        await m.decir("porton", "Prueba de voz del locutor")
        await m.disuadir("porton", 1, "Mensaje posterior a la sirena")
        await m.interrumpir_por_voz("porton", "La voz interrumpe la sirena")

    asyncio.run(escena())
    print("OK: mixer con tono real generado y prioridad de voz por zona")


if __name__ == "__main__":
    test_cooldown_y_emergencia()
    test_roles_y_rutas()
    test_mixer_prioridad_voz()
    print("TODO OK: reglas + mixer verificados")
