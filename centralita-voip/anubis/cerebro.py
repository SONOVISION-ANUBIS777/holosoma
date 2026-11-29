"""ANUBIS — cerebro de intenciones en español.

Interpreta peticiones del usuario y eventos del sistema, decide respuestas
y acciones (llamar extensiones, avisar por voz telefónica, silenciar, etc.).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime

EXTENSIONES = ("100", "101", "102", "103", "104", "gsm")


@dataclass
class EstadoSistema:
    extensiones_registradas: set[str] = field(default_factory=set)
    canales_activos: int = 0
    alertas_recibidas: int = 0
    nivel_maximo: str = "—"
    ultima_alerta: str = ""
    silencio: bool = False


@dataclass
class Respuesta:
    texto: str
    accion: dict | None = None


def _resumen_estado(estado: EstadoSistema) -> str:
    if estado.extensiones_registradas:
        extensiones = ", ".join(sorted(estado.extensiones_registradas))
    else:
        extensiones = "ninguna todavía"
    nivel = estado.nivel_maximo if estado.alertas_recibidas else "sin alertas"
    return (
        f"Sistema operativo. Extensiones conectadas: {extensiones}. "
        f"Llamadas en curso: {estado.canales_activos}. "
        f"Alertas de riesgo recibidas: {estado.alertas_recibidas} ({nivel})."
    )


class Cerebro:
    @staticmethod
    def _normalizar(texto: str) -> str:
        texto = texto.lower().strip()
        for origen, limpio in (("á", "a"), ("é", "e"), ("í", "i"), ("ó", "o"), ("ú", "u"), ("ü", "u"), ("ñ", "n")):
            texto = texto.replace(origen, limpio)
        return texto

    def responder(self, texto_usuario: str, estado: EstadoSistema) -> Respuesta:
        texto = self._normalizar(texto_usuario)
        ahora = datetime.now()

        if re.search(r"\b(estado|situacion|resumen|como esta|como va todo|diagnostico)\b", texto):
            return Respuesta(_resumen_estado(estado))

        if re.search(r"\b(alertas?|riesgo|extorsion)\b", texto):
            if not estado.alertas_recibidas:
                return Respuesta("No tengo registradas alertas de extorsión. Todo tranquilo por ahora.")
            return Respuesta(
                f"He registrado {estado.alertas_recibidas} alertas. Nivel máximo: {estado.nivel_maximo}. "
                f"Última: {estado.ultima_alerta}"
            )

        llamada = re.search(
            r"\bllama(?:r|me)?\s+(?:a\s+)?(?:la\s+)?(?:extension\s+)?"
            r"(100|101|102|103|104|gsm)\b",
            texto,
        )
        if llamada:
            destino = llamada.group(1)
            return Respuesta(
                f"Llamando a la extensión {destino}.",
                accion={"tipo": "llamar", "destino": destino},
            )

        aviso = re.search(r"\bavisa?(?:le)?\s+a\s+(?:la\s+)?(100|101|102|103|104)\s*[:,]?\s*(.+)", texto)
        if aviso:
            destino, mensaje = aviso.group(1), aviso.group(2).strip()
            return Respuesta(
                f"Aviso a la extensión {destino}: {mensaje}",
                accion={"tipo": "avisar", "destino": destino, "mensaje": mensaje},
            )

        if re.search(r"\b(silencio|callate|silencia|basta)\b", texto):
            estado.silencio = True
            return Respuesta("De acuerdo, permanezco en silencio. Los eventos seguirán registrándose.")

        if re.search(r"\b(activa|quita|desactiva)\s+(el\s+)?(sonido|silencio)\b", texto):
            estado.silencio = False
            return Respuesta("Sonido reactivado. Volveré a hablar cuando acontezca algo.")

        if re.search(r"\b(quien eres|como te llamas|que eres)\b", texto):
            return Respuesta(
                "Soy ANUBIS, el guardián de tu centralita. Monitorizo las llamadas, detecto extorsión "
                "y te informo por voz de todo lo que acontece en el sistema."
            )

        if re.search(r"\b(hora|que dia es)\b", texto):
            return Respuesta(f"Son las {ahora.strftime('%H:%M')} del {ahora.strftime('%d de %B de %Y')}.")

        if re.search(r"\b(ayuda|que puedes hacer|comandos)\b", texto):
            return Respuesta(
                "Puedes preguntarme por el estado del sistema, las alertas, la hora; pedirme llamar a una "
                "extensión, por ejemplo: llama a la 101; o avisar a alguien: avisa a la 100: ya llegó la comida."
            )

        return Respuesta(
            "No entendí esa petición. Puedes decir: estado, alertas, ayuda, llama a la 101, "
            "o avisa a la 100: tu mensaje."
        )

    def reaccionar_a_alerta(self, alerta: dict) -> str:
        nivel = str(alerta.get("risk_level", "LOW")).upper()
        puntaje = alerta.get("risk_score", 0)
        if nivel in ("HIGH", "CRITICAL"):
            return (
                f"Atención: alerta de extorsión nivel {nivel} con puntaje {puntaje} de 100. "
                f"{alerta.get('recommended_action', '')}"
            )
        return f"Precaución: actividad sospechosa con puntaje {puntaje} de 100."
