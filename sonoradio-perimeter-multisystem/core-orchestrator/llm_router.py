"""Router de LLM: Ollama local por rutas de llaves, con respaldo opcional a Gemini.

Prioridad: API_KEY_SOCIEDAD para contextos population/services/society y
API_KEY_6 / API_KEY_5 para el resto. Si Ollama falla o no responde, se intenta
Gemini (solo si GEMINI_API_KEY existe). Si todo falla, se devuelve un mensaje
determinista basado en la decisión del motor de reglas (el sistema nunca calla).
"""

from __future__ import annotations

import logging
import os

import httpx
from rules_engine import Decision, EventoPerimetro

log = logging.getLogger("sonoradio.llm")

MENSAJES_RESERVA = {
    0: "Zona monitoreada. Todo bajo control.",
    1: "Atención. Se detectó actividad en esta zona. Identifícate, por favor.",
    2: "¡Alto! Zona restringida. Este perímetro está monitoreado y grabado. Retírate de inmediato.",
}


class RouterLLM:
    def __init__(self) -> None:
        self.ollama = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
        self.modelo_sociedad = os.environ.get("OLLAMA_MODELO_SOCIEDAD", "qwen2.5:0.5b")
        self.modelo_general = os.environ.get("OLLAMA_MODELO_GENERAL", "qwen2.5:0.5b")
        self.clave_sociedad = os.environ.get("API_KEY_SOCIEDAD", "")
        self.clave_6 = os.environ.get("API_KEY_6", "")
        self.clave_5 = os.environ.get("API_KEY_5", "")
        self.clave_gemini = os.environ.get("GEMINI_API_KEY", "")
        self._rotacion = 0

    def _ruta_general(self) -> tuple[str, str]:
        """Alterna entre API_KEY_6 y API_KEY_5 para repartir la carga."""
        self._rotacion += 1
        if self._rotacion % 2 == 0 and self.clave_5:
            return self.modelo_general, self.clave_5
        return self.modelo_general, self.clave_6 or self.clave_5

    def _ruta_sociedad(self) -> tuple[str, str]:
        return self.modelo_sociedad, self.clave_sociedad

    def _prompt(self, ev: EventoPerimetro, dec: Decision) -> str:
        return (
            "Eres el operador de seguridad de SonoRadio Perimeter. Un sensor del perímetro reportó:\n"
            f"Zona: {ev.zona} | Rol: {ev.rol} | Severidad: {ev.severidad} | Confianza: {ev.confianza:.2f}\n"
            f"Detalle: {ev.detalle}\n"
            f"Decisión automática: modo de audio {dec.audio_mode}, nivel de disuasión {dec.deterrence_level}.\n"
            "Redacta el mensaje que el locutor del sistema dirá por la bocina de esa zona (máximo 2 frases, "
            "en español, sin markdown). Si es un residente o personal de servicios, sé cordial; si es un "
            "intruso, ordena retirarse con firmeza. No agregues nada más que el mensaje."
        )

    async def _ollama(self, modelo: str, clave: str, prompt: str) -> str:
        cabeceras = {"Authorization": f"Bearer {clave}"} if clave else {}
        async with httpx.AsyncClient(timeout=30) as cliente:
            r = await cliente.post(
                f"{self.ollama}/api/chat",
                json={
                    "model": modelo,
                    "messages": [{"role": "user", "content": prompt}],
                    "stream": False,
                    "options": {"temperature": 0.6, "num_predict": 80},
                },
                headers=cabeceras,
            )
            r.raise_for_status()
            datos = r.json()
            return str(datos["message"]["content"]).strip()

    async def _gemini(self, prompt: str) -> str:
        async with httpx.AsyncClient(timeout=30) as cliente:
            r = await cliente.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent"
                f"?key={self.clave_gemini}",
                json={"contents": [{"parts": [{"text": prompt}]}]},
            )
            r.raise_for_status()
            datos = r.json()
            return str(datos["candidates"][0]["content"]["parts"][0]["text"]).strip()

    async def razonar(self, ev: EventoPerimetro, dec: Decision) -> dict[str, str]:
        """Devuelve {"texto", "ruta", "motivo"} del mensaje que dirá el locutor."""
        prompt = self._prompt(ev, dec)
        modelo, clave = self._ruta_sociedad() if dec.ruta_llm == "sociedad" else self._ruta_general()
        try:
            texto = await self._ollama(modelo, clave, prompt)
            if texto:
                return {"texto": texto, "ruta": f"ollama/{modelo}", "motivo": "ruta principal"}
        except Exception as exc:
            log.info("Ollama sin respuesta en ruta %s: %s", modelo, exc)
        if self.clave_gemini:
            try:
                texto = await self._gemini(prompt)
                if texto:
                    return {"texto": texto, "ruta": "gemini", "motivo": "respaldo: Ollama no respondió"}
            except Exception as exc:
                log.info("Gemini sin respuesta: %s", exc)
        return {
            "texto": MENSAJES_RESERVA[dec.deterrence_level],
            "ruta": "reglas",
            "motivo": "sin LLM disponible: mensaje determinista",
        }
