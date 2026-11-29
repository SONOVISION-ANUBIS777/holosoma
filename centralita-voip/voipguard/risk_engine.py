"""Motor de detección de extorsión en español.

Port fiel del SpanishExtortionRuleEngine (Dart) del proyecto VoIPGuard:
mismas dimensiones, pesos, penalizaciones y umbrales.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from enum import Enum


class Dimension(str, Enum):
    AMENAZA_EMERGENCIA = "AMENAZA_EMERGENCIA"
    AISLAMIENTO_CONTROL = "AISLAMIENTO_CONTROL"
    EXTRACCION_ECONOMICA = "EXTRACCION_ECONOMICA"
    AUTORIDAD_URGENCIA = "AUTORIDAD_URGENCIA"


BASE_WEIGHTS: dict[Dimension, int] = {
    Dimension.AMENAZA_EMERGENCIA: 35,
    Dimension.AISLAMIENTO_CONTROL: 30,
    Dimension.EXTRACCION_ECONOMICA: 35,
    Dimension.AUTORIDAD_URGENCIA: 20,
}

DIMENSION_RULES: dict[Dimension, list[re.Pattern[str]]] = {
    Dimension.AMENAZA_EMERGENCIA: [
        re.compile(
            r"\b(tenemos|tengo|agarramos|levantamos) a tu (familiar|hijo|hija|esposo|esposa|"
            r"hermano|hermana|mama|papa|sobrino|sobrina|nieto|nieta)\b"
        ),
        re.compile(
            r"\b(esta secuestrad[oa]|lo tenemos secuestrad[oa]|la tenemos secuestrad[oa]|"
            r"sufrio un accidente|esta detenid[oa])\b"
        ),
        re.compile(r"\b(cartel|grupo armado|comando|sicarios|plaza|te tenemos ubicado|sabemos donde vives)\b"),
        re.compile(r"\b(si no cooperas|le vamos a hacer dano|lo vamos a matar|la vamos a matar|balazo)\b"),
    ],
    Dimension.AISLAMIENTO_CONTROL: [
        re.compile(r"\b(no cuelgues|prohibido colgar|ni se te ocurra colgar)\b"),
        re.compile(r"\b(no le marques|no le llames|no le avises|no hables) a (nadie|la policia|tu familia)\b"),
        re.compile(
            r"\b(salte de tu casa|sal de ahi|vete a un hotel|metete al bano|apaga el otro telefono|ponlo en silencio)\b"
        ),
        re.compile(r"\b(manten la linea abierta|no cortes la llamada)\b"),
    ],
    Dimension.EXTRACCION_ECONOMICA: [
        re.compile(r"\b(deposita|depositar|haz el deposito|transferencia|transfiere|spei)\b"),
        re.compile(
            r"\b(oxxo|seven|farmacia|tienda de conveniencia|tarjeta de regalo|google play|amazon|paysafecard)\b"
        ),
        re.compile(r"\b(codigo de verificacion|codigo de seis digitos|clave de seguridad|nip|token|cvv)\b"),
        re.compile(r"\b(cuanto dinero tienes|cuanto traes en la cuenta|vaciar la cuenta|rescate|cuota|multa)\b"),
    ],
    Dimension.AUTORIDAD_URGENCIA: [
        re.compile(r"\b(comandante|fiscalia|ministerio publico|policia ministerial|guardia nacional|patrulla|juez)\b"),
        re.compile(r"\b(orden de aprehension|carpeta de investigacion|reporte de extorsion|bloqueo de cuenta)\b"),
        re.compile(
            r"\b(tienes \d+ minutos|en menos de \d+ minutos|ahorita mismo|ultima advertencia|corre el tiempo)\b"
        ),
    ],
}

BENIGN_CONTEXT_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"\b(esta llamada puede ser grabada|aviso de privacidad|encuesta de satisfaccion)\b"),
    re.compile(r"\b(paqueteria|repartidor|estoy afuera de su domicilio|confirmar su cita)\b"),
]


def normalize_spanish(text: str) -> str:
    text = text.lower()
    for src, dst in (
        ("á", "a"),
        ("é", "e"),
        ("í", "i"),
        ("ó", "o"),
        ("ú", "u"),
        ("ü", "u"),
        ("ñ", "n"),
    ):
        text = text.replace(src, dst)
    text = re.sub(r"[^\w\s]", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


@dataclass(frozen=True)
class RuleMatchDetail:
    dimension: Dimension
    matched_snippet: str
    second_detected: int


@dataclass(frozen=True)
class RiskEvaluation:
    score: int
    tier: str
    matches: tuple[RuleMatchDetail, ...] = ()
    recommended_action: str = ""

    @property
    def matched_categories(self) -> list[str]:
        return sorted({m.dimension.value for m in self.matches})

    @property
    def is_alert_worthy(self) -> bool:
        return self.tier in ("MEDIUM", "HIGH", "CRITICAL")

    @property
    def is_high_or_critical(self) -> bool:
        return self.tier in ("HIGH", "CRITICAL")


_LOW_ACTION = "Monitoreo activo sin señales críticas."


class SpanishExtortionRuleEngine:
    def __init__(
        self,
        is_unknown_contact: bool = True,
        network_risk_bonus: int = 0,
        call_start_time: float | None = None,
    ) -> None:
        self.is_unknown_contact = is_unknown_contact
        self.network_risk_bonus = max(0, min(15, int(network_risk_bonus)))
        self._call_start_time = call_start_time if call_start_time is not None else time.monotonic()
        self._triggered_dimensions: set[Dimension] = set()
        self._match_history: list[RuleMatchDetail] = []
        self._legitimate_context_penalty = 0

    def evaluate_chunk(self, raw_transcript: str) -> RiskEvaluation:
        normalized = normalize_spanish(raw_transcript)
        if normalized:
            elapsed = max(0, min(3600, int(time.monotonic() - self._call_start_time)))

            for dimension, rules in DIMENSION_RULES.items():
                if dimension in self._triggered_dimensions:
                    continue
                for regex in rules:
                    match = regex.search(normalized)
                    if match:
                        self._triggered_dimensions.add(dimension)
                        self._match_history.append(
                            RuleMatchDetail(
                                dimension=dimension,
                                matched_snippet=match.group(0),
                                second_detected=elapsed,
                            )
                        )
                        break

            if any(p.search(normalized) for p in BENIGN_CONTEXT_PATTERNS):
                self._legitimate_context_penalty = 15

        return self._build_current_evaluation()

    def _build_current_evaluation(self) -> RiskEvaluation:
        score = 10 if self.is_unknown_contact else 0
        score += self.network_risk_bonus

        for dimension in self._triggered_dimensions:
            score += BASE_WEIGHTS[dimension]

        has_amenaza = Dimension.AMENAZA_EMERGENCIA in self._triggered_dimensions
        has_aislamiento = Dimension.AISLAMIENTO_CONTROL in self._triggered_dimensions
        has_economica = Dimension.EXTRACCION_ECONOMICA in self._triggered_dimensions

        if (has_amenaza and has_aislamiento) or (has_amenaza and has_economica) or (has_aislamiento and has_economica):
            score += 15

        early_aggressive = any(
            m.dimension in (Dimension.AMENAZA_EMERGENCIA, Dimension.AISLAMIENTO_CONTROL) and m.second_detected <= 25
            for m in self._match_history
        )
        if early_aggressive:
            score += 10

        if not has_amenaza and not has_aislamiento:
            score -= self._legitimate_context_penalty

        final_score = max(0, min(100, score))

        if final_score >= 80:
            tier = "CRITICAL"
            action = (
                "ALERTA CRÍTICA: Cuelga ahora, no transfieras dinero ni compartas códigos y verifica por otro medio."
            )
        elif final_score >= 60:
            tier = "HIGH"
            action = "RIESGO ALTO: Patrón de presión o amenaza. Cuelga y confirma por un canal independiente."
        elif final_score >= 35:
            tier = "MEDIUM"
            action = "PRECAUCIÓN: Señales de urgencia o presión. No proporciones datos personales ni códigos."
        else:
            tier = "LOW"
            action = _LOW_ACTION

        return RiskEvaluation(
            score=final_score,
            tier=tier,
            matches=tuple(self._match_history),
            recommended_action=action,
        )
