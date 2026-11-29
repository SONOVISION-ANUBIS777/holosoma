"""ANUBIS — salida de voz real (TTS offline).

Piper en español como motor principal; espeak-ng como respaldo si Piper
falla, para que ANUBIS siempre pueda hablar.
"""

from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path

DIR_VOZ = Path("/tmp/anubis-voz")


class Voz:
    def __init__(self, modelo: Path, dir_asterisco: Path | None = None) -> None:
        self.modelo = modelo
        self.dir_cache = DIR_VOZ
        self.dir_cache.mkdir(parents=True, exist_ok=True)
        self.dir_asterisco = dir_asterisco
        if self.dir_asterisco is not None:
            try:
                self.dir_asterisco.mkdir(parents=True, exist_ok=True)
            except OSError:
                pass

    def _ruta_para(self, texto: str) -> Path:
        clave = hashlib.blake2b(texto.encode(), digest_size=8).hexdigest()
        return self.dir_cache / f"anubis-{clave}.wav"

    def sintetizar(self, texto: str) -> Path:
        salida = self._ruta_para(texto)
        if salida.exists():
            return salida
        self._generar(texto, salida)
        return salida

    def _generar(self, texto: str, salida: Path) -> None:
        try:
            subprocess.run(
                [
                    "piper",
                    "--model",
                    str(self.modelo),
                    "--output_file",
                    str(salida),
                ],
                input=texto.encode(),
                check=True,
                capture_output=True,
                timeout=120,
            )
            if salida.exists():
                return
        except (subprocess.SubprocessError, FileNotFoundError):
            pass

        subprocess.run(
            ["espeak-ng", "-v", "es-419", "-s", "150", "-w", str(salida), texto],
            check=True,
            capture_output=True,
            timeout=60,
        )

    def archivo_asterisco(self, texto: str) -> str:
        """Genera WAV 8 kHz para Playback de Asterisk y devuelve el nombre sin extensión."""
        if self.dir_asterisco is None:
            raise RuntimeError("Sin directorio de sonidos de Asterisk configurado")
        clave = hashlib.blake2b(texto.encode(), digest_size=8).hexdigest()
        destino = self.dir_asterisco / f"anubis-{clave}.wav"
        if not destino.exists():
            origen = self.sintetizar(texto)
            subprocess.run(
                [
                    "sox",
                    str(origen),
                    "-r",
                    "8000",
                    "-c",
                    "1",
                    "-b",
                    "16",
                    str(destino),
                ],
                check=True,
                capture_output=True,
                timeout=60,
            )
        return destino.stem
