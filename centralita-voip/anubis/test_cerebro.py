"""Pruebas del cerebro de ANUBIS.

Ejecutar dentro de anubis/:  python3 test_cerebro.py
"""

from cerebro import Cerebro, EstadoSistema


def test_estado() -> None:
    estado = EstadoSistema()
    estado.extensiones_registradas = {"100", "101"}
    estado.canales_activos = 2
    r = Cerebro().responder("¿cómo está el estado del sistema?", estado)
    assert "100" in r.texto and "101" in r.texto and r.accion is None


def test_alertas_sin_registros() -> None:
    r = Cerebro().responder("dame las alertas", EstadoSistema())
    assert "No tengo registradas alertas" in r.texto


def test_llamar_extension() -> None:
    r = Cerebro().responder("ANUBIS llama a la 101", EstadoSistema())
    assert r.accion == {"tipo": "llamar", "destino": "101"}
    assert "101" in r.texto


def test_avisar_extension() -> None:
    r = Cerebro().responder("avisa a la 100: ya llegó la comida", EstadoSistema())
    assert r.accion is not None
    assert r.accion["tipo"] == "avisar"
    assert r.accion["destino"] == "100"
    assert "comida" in r.accion["mensaje"]


def test_silencio() -> None:
    estado = EstadoSistema()
    Cerebro().responder("silencio", estado)
    assert estado.silencio is True
    Cerebro().responder("activa el sonido", estado)
    assert estado.silencio is False


def test_identidad() -> None:
    r = Cerebro().responder("¿quién eres?", EstadoSistema())
    assert "ANUBIS" in r.texto


def test_desconocido() -> None:
    r = Cerebro().responder("quiero una pizza de piña", EstadoSistema())
    assert "No entendí" in r.texto


def test_reaccion_alerta_critica() -> None:
    alerta = {
        "risk_level": "CRITICAL",
        "risk_score": 100,
        "recommended_action": "Cuelga ahora.",
    }
    texto = Cerebro().reaccionar_a_alerta(alerta)
    assert "CRITICAL" in texto and "100" in texto


if __name__ == "__main__":
    test_estado()
    test_alertas_sin_registros()
    test_llamar_extension()
    test_avisar_extension()
    test_silencio()
    test_identidad()
    test_desconocido()
    test_reaccion_alerta_critica()
    print("OK: todas las pruebas del cerebro de ANUBIS pasan")
