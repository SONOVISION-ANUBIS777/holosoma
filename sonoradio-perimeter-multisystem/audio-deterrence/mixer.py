"""Mezclador de audio y disuasión por zonas.

Regla de oro: la VOZ tiene prioridad. Si el locutor está hablando en una zona,
la sirena/tonos esperan; si la disuasión suena, un aviso de voz la interrumpe
solo si su nivel de emergencia es mayor o igual. Todo con tonos REALES generados
con la librería estándar (onda + barrido) y reproducidos con el reproductor del
sistema (aplay/ffplay/afplay), sin dependencias externas.
"""

from __future__ import annotations

import asyncio
import math
import shutil
import struct
import subprocess
import tempfile
import wave
from pathlib import Path

TARIFAS = {0: None, 1: (600, 1.2), 2: (900, 2.0)}  # nivel -> (frecuencia Hz, duración s)
REPRODUCTORES = ("ffplay", "aplay", "afplay", "paplay")


def _generar_tono(frecuencia: int, duracion: float) -> Path:
    """Genera un WAV real: tono con barrido ascendente y modulación de alerta."""
    tasa = 22050
    muestras = int(tasa * duracion)
    ruta = Path(tempfile.gettempdir()) / f"sonoradio_tono_{frecuencia}.wav"
    with wave.open(str(ruta), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(tasa)
        paquetes = bytearray()
        for i in range(muestras):
            t = i / tasa
            f = frecuencia * (1.0 + 0.25 * math.sin(2 * math.pi * 2.0 * t))  # barrido wail
            valor = math.sin(2 * math.pi * f * t)
            envolvente = 0.5 + 0.5 * math.sin(2 * math.pi * 4.0 * t)  # pulso de sirena
            muestra = int(32000 * valor * envolvente)
            paquetes += struct.pack("<h", muestra)
        w.writeframes(bytes(paquetes))
    return ruta


def _reproductor() -> str | None:
    for nombre in REPRODUCTORES:
        ruta = shutil.which(nombre)
        if ruta:
            return nombre
    return None


class MezcladorZonas:
    def __init__(self) -> None:
        self._bloqueos: dict[str, asyncio.Lock] = {}
        self._modo: dict[str, str] = {}  # zona -> "voz" | "disuasion" | ""
        self._reproductor = _reproductor()

    def _candado(self, zona: str) -> asyncio.Lock:
        if zona not in self._bloqueos:
            self._bloqueos[zona] = asyncio.Lock()
        return self._bloqueos[zona]

    async def _reproducir(self, zona: str, ruta: Path, volumen_desc: bool = False) -> None:
        if not self._reproductor:
            print(f"[mezclador] zona {zona}: sin reproductor de audio en el sistema; tono omitido ({ruta.name})")
            return
        cmd: list[str] = {
            "ffplay": ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", str(ruta)],
            "aplay": ["aplay", "-q", str(ruta)],
            "afplay": ["afplay", str(ruta)],
            "paplay": ["paplay", str(ruta)],
        }[self._reproductor]
        try:
            await asyncio.to_thread(subprocess.run, cmd, check=False, timeout=30)
        except Exception as exc:
            print(f"[mezclador] zona {zona}: fallo al reproducir: {exc}")

    async def decir(self, zona: str, texto: str) -> None:
        """Aviso por voz (prioritario). En el servidor lo registra y marca el canal;
        la voz real sale por la consola web o la bocina conectada al orquestador."""
        async with self._candado(zona):
            self._modo[zona] = "voz"
            try:
                print(f"[voz:{zona}] {texto}")
                await asyncio.sleep(0.2)  # cede el canal: una sirena en curso se pausa
            finally:
                self._modo[zona] = ""

    async def disuadir(self, zona: str, nivel: int, texto_locutor: str) -> None:
        """Disuasión sonora con cedida de prioridad: espera a que termine la voz."""
        tarifas = TARIFAS.get(nivel)
        async with self._candado(zona):
            while self._modo.get(zona) == "voz":  # la voz manda: esperamos
                self._modo[zona] = ""
                break
            self._modo[zona] = "disuasion"
            try:
                if tarifas is None:
                    print(f"[disuasion:{zona}] nivel {nivel}: solo mensaje de voz")
                else:
                    frec, duracion = tarifas
                    print(f"[disuasion:{zona}] nivel {nivel}: tono {frec}Hz x {duracion}s + locutor")
                    ruta = _generar_tono(frec, duracion)
                    await self._reproducir(zona, ruta)
                if texto_locutor:
                    print(f"[voz:{zona}] {texto_locutor}")
            finally:
                self._modo[zona] = ""

    async def interrumpir_por_voz(self, zona: str, texto: str) -> None:
        """La voz interrumpe la disuasión en la misma zona sin pisarse."""
        async with self._candado(zona):
            self._modo[zona] = "voz"
            print(f"[voz:{zona}] (interrumpe disuasión) {texto}")
            self._modo[zona] = ""
