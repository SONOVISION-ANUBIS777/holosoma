"""Pruebas del motor de riesgo de VoIPGuard.

Ejecutar en el servidor o en la carpeta voipguard/:  python3 test_risk_engine.py
"""

from risk_engine import SpanishExtortionRuleEngine, normalize_spanish


def test_guion_extorsion_critico() -> None:
    e = SpanishExtortionRuleEngine(is_unknown_contact=True, call_start_time=0)
    e.evaluate_chunk("tenemos a tu hijo, esta secuestrado, no cuelgues, no le avises a la policia")
    r = e.evaluate_chunk("tienes 10 minutos, deposita en oxxo, si no cooperas le vamos a hacer dano")
    assert r.tier == "CRITICAL" and r.score == 100
    assert set(r.matched_categories) == {
        "AMENAZA_EMERGENCIA",
        "AISLAMIENTO_CONTROL",
        "EXTRACCION_ECONOMICA",
        "AUTORIDAD_URGENCIA",
    }


def test_llamada_benigna() -> None:
    e = SpanishExtortionRuleEngine(is_unknown_contact=True, call_start_time=0)
    e.evaluate_chunk("buenos dias, esta llamada puede ser grabada, aviso de privacidad")
    r = e.evaluate_chunk("somos paqueteria, estoy afuera de su domicilio para confirmar su cita")
    assert r.tier == "LOW" and r.score == 0


def test_extraccion_parcial_precaucion() -> None:
    e = SpanishExtortionRuleEngine(is_unknown_contact=True, call_start_time=0)
    r = e.evaluate_chunk("necesitamos que hagas el deposito por transferencia con el codigo de verificacion")
    assert r.tier == "MEDIUM" and 35 <= r.score < 60


def test_contacto_conocido_senales() -> None:
    e = SpanishExtortionRuleEngine(is_unknown_contact=False, call_start_time=0)
    r = e.evaluate_chunk("hola mama, ya voy llegando a casa")
    assert r.tier == "LOW" and r.score == 0


def test_normalizacion() -> None:
    assert normalize_spanish("Mañana, Ñoño; SÍ!") == "manana nono si"


if __name__ == "__main__":
    test_guion_extorsion_critico()
    test_llamada_benigna()
    test_extraccion_parcial_precaucion()
    test_contacto_conocido_senales()
    test_normalizacion()
    print("OK: todas las pruebas del motor de riesgo pasan")
