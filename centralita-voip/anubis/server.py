"""ANUBIS — servidor del asistente de voz.

Integra: cerebro de intenciones, voz Piper (offline), monitoreo AMI de la
centralita y suscripción a las alertas de VoIPGuard. Habla por el panel web
y puede llamar a las extensiones y hablar por teléfono.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from pathlib import Path

from aiohttp import ClientSession, WSMsgType, web
from ami import ClienteAmi, MonitorCentralita
from cerebro import Cerebro, EstadoSistema
from conector import AutorizacionConector, CorsWeb, especificacion_openapi, manejar_mcp
from voz import Voz

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("anubis")

PUERTO = int(os.environ.get("PUERTO", "8081"))
AMI_HOST = os.environ.get("ANUBIS_AMI_HOST", "127.0.0.1")
AMI_PUERTO = int(os.environ.get("ANUBIS_AMI_PORT", "5038"))
AMI_USUARIO = os.environ.get("ANUBIS_AMI_USER", "anubis")
AMI_CLAVE = os.environ.get("ANUBIS_AMI_PASS", "")
VOIPGUARD_WS = os.environ.get("VOIPGUARD_WS", "ws://127.0.0.1:8080/ws")
VOIPGUARD_HTTP = os.environ.get("VOIPGUARD_HTTP", "http://127.0.0.1:8080")
CLAVE_API = os.environ.get("ANUBIS_API_KEY", "")
MODELO_PIPER = Path(os.environ.get("PIPER_MODEL", "/opt/piper/es_MX-ald-medium.onnx"))
DIR_SONIDOS = Path(os.environ.get("SONIDOS_DIR", "/sonidos-anubis"))

estado = EstadoSistema()
cerebro = Cerebro()
monitor = MonitorCentralita(estado)
voz = Voz(MODELO_PIPER, DIR_SONIDOS)
cliente_ami = ClienteAmi(AMI_HOST, AMI_PUERTO, AMI_USUARIO, AMI_CLAVE, monitor.al_evento)
NAVEGADORES: set[web.WebSocketResponse] = set()


async def hablar_en_navegadores(texto: str, sintetizar_audio: bool = True) -> None:
    audio_url: str | None = None
    if sintetizar_audio:
        try:
            ruta = await asyncio.to_thread(voz.sintetizar, texto)
            audio_url = f"/voz/{ruta.name}"
        except Exception as exc:
            log.error("TTS fallo: %s", exc)
    await difundir({"tipo": "anuncio", "texto": texto, "audio": audio_url})


async def _enviar_seguro(ws: web.WebSocketResponse, mensaje: str) -> bool:
    try:
        await ws.send_str(mensaje)
        return True
    except Exception:
        return False


async def difundir(payload: dict) -> None:
    mensaje = json.dumps(payload, ensure_ascii=False)
    for ws in list(NAVEGADORES):
        if not await _enviar_seguro(ws, mensaje):
            NAVEGADORES.discard(ws)


EXTENSIONES_INTERNAS = ("100", "101", "102", "103", "104", "gsm")


async def ejecutar_accion(accion: dict) -> str:
    tipo = accion.get("tipo")
    destino = str(accion.get("destino", ""))
    if tipo == "llamar":
        saludo = "Hola, aquí ANUBIS. Esta es una llamada de prueba de tu centralita."
        try:
            archivo = await asyncio.to_thread(voz.archivo_asterisco, saludo)
        except Exception as exc:
            log.error("No pude sintetizar la llamada: %s", exc)
            return "No pude generar la voz para la llamada."
        resultado = await cliente_ami.originate(destino, "Playback", f"anubis/{archivo}")
        if resultado.get("Response") != "Success":
            return "No pude llamar: la centralita no respondió."
        return f"Llamando a la extensión {destino}."
    if tipo == "llamar_numero":
        resultado = await cliente_ami.originate_canal(f"PJSIP/{destino}@gsm", "Playback", "anubis-salida")
        if resultado.get("Response") != "Success":
            return f"No pude llamar al {destino}: revisa la pasarela GSM."
        return f"Llamando al {destino} por la SIM."
    if tipo == "avisar":
        mensaje = str(accion.get("mensaje", ""))
        try:
            archivo = await asyncio.to_thread(voz.archivo_asterisco, f"Aviso: {mensaje}")
        except Exception as exc:
            log.error("No pude sintetizar el aviso: %s", exc)
            return "No pude generar la voz del aviso."
        resultado = await cliente_ami.originate(destino, "Playback", f"anubis/{archivo}")
        if resultado.get("Response") == "Success":
            return f"Llamando a la extensión {destino} para avisar: {mensaje}"
        return f"No pude llamar a la extensión {destino}."
    return "Acción desconocida."


async def tarea_ami() -> None:
    await cliente_ami.conectar()


async def tarea_voipguard() -> None:
    while True:
        try:
            async with ClientSession() as sesion, sesion.ws_connect(VOIPGUARD_WS) as ws:
                log.info("Conectado a VoIPGuard: %s", VOIPGUARD_WS)
                async for msg in ws:
                    if msg.type == WSMsgType.TEXT:
                        await procesar_alerta_voipguard(json.loads(msg.data))
                    elif msg.type in (WSMsgType.CLOSED, WSMsgType.ERROR):
                        break
        except Exception as exc:
            log.info("VoIPGuard sin conexión (%s); reintentando en 10 s", exc)
        await asyncio.sleep(10)


RANGO_NIVEL = {"—": 0, "LOW": 1, "MEDIUM": 2, "HIGH": 3, "CRITICAL": 4}


async def procesar_alerta_voipguard(alerta: dict) -> None:
    estado.alertas_recibidas += 1
    nivel = str(alerta.get("risk_level", "LOW")).upper()
    if RANGO_NIVEL.get(nivel, 1) > RANGO_NIVEL.get(estado.nivel_maximo, 0):
        estado.nivel_maximo = nivel
    estado.ultima_alerta = "{} ({}/100)".format(alerta.get("risk_level", ""), alerta.get("risk_score", 0))
    texto = cerebro.reaccionar_a_alerta(alerta)
    await difundir({"tipo": "alerta", "alerta": alerta, "texto": texto})
    if not estado.silencio and nivel in ("MEDIUM", "HIGH", "CRITICAL"):
        await hablar_en_navegadores(texto)


async def pagina_inicio(_request: web.Request) -> web.FileResponse:
    return web.FileResponse(Path(__file__).parent / "static" / "anubis.html")


async def preguntar(texto_usuario: str) -> dict:
    texto_usuario = texto_usuario.strip()
    if not texto_usuario:
        return {"texto": "No escuché nada. Repítelo, por favor.", "audio": None}
    respuesta = cerebro.responder(texto_usuario, estado)
    if respuesta.accion is not None:
        respuesta.texto = await ejecutar_accion(respuesta.accion)
    audio_url: str | None = None
    try:
        ruta = await asyncio.to_thread(voz.sintetizar, respuesta.texto)
        audio_url = f"/voz/{ruta.name}"
    except Exception as exc:
        log.error("TTS fallo: %s", exc)
    await difundir({"tipo": "respuesta", "texto": respuesta.texto, "audio": audio_url})
    return {"texto": respuesta.texto, "audio": audio_url}


async def api_preguntar(request: web.Request) -> web.Response:
    datos = await request.json()
    return web.json_response(await preguntar(str(datos.get("texto", ""))))


def estado_actual() -> dict:
    return {
        "extensiones": sorted(estado.extensiones_registradas),
        "llamadas_en_curso": estado.canales_activos,
        "alertas": estado.alertas_recibidas,
        "nivel_maximo": estado.nivel_maximo,
        "silencio": estado.silencio,
        "asistente": "ANUBIS",
    }


async def api_estado(_request: web.Request) -> web.Response:
    return web.json_response(estado_actual())


async def alertas_recientes(limite: int = 20) -> list:
    try:
        async with ClientSession() as sesion, sesion.get(f"{VOIPGUARD_HTTP}/api/alertas") as respuesta:
            if respuesta.status != 200:
                return []
            alertas = await respuesta.json()
            return alertas[:limite]
    except Exception as exc:
        log.info("Sin conexión con VoIPGuard: %s", exc)
        return []


async def conector_estado(_request: web.Request) -> web.Response:
    return web.json_response(estado_actual())


async def conector_preguntar(request: web.Request) -> web.Response:
    datos = await request.json()
    return web.json_response(await preguntar(str(datos.get("texto", ""))))


async def conector_llamar(request: web.Request) -> web.Response:
    datos = await request.json()
    destino = str(datos.get("destino", "")).strip()
    if not destino:
        return web.json_response({"error": "Falta destino"}, status=400)
    tipo = "llamar" if destino in EXTENSIONES_INTERNAS else "llamar_numero"
    texto = await ejecutar_accion({"tipo": tipo, "destino": destino})
    return web.json_response({"texto": texto})


async def conector_avisar(request: web.Request) -> web.Response:
    datos = await request.json()
    destino = str(datos.get("destino", "")).strip()
    mensaje = str(datos.get("mensaje", "")).strip()
    if not destino or not mensaje:
        return web.json_response({"error": "Faltan destino o mensaje"}, status=400)
    texto = await ejecutar_accion({"tipo": "avisar", "destino": destino, "mensaje": mensaje})
    return web.json_response({"texto": texto})


async def conector_alertas(request: web.Request) -> web.Response:
    limite = int(request.query.get("limite", "20"))
    return web.json_response(await alertas_recientes(limite))


async def conector_openapi(request: web.Request) -> web.Response:
    base_url = f"http://{request.host}"
    return web.json_response(especificacion_openapi(base_url))


async def conector_capacidades(_request: web.Request) -> web.Response:
    from conector import esquemaherramientas

    return web.json_response(
        {
            "servidor": "ANUBIS — centralita VoIP propia",
            "autenticacion": "cabecera X-API-Key (o Authorization: Bearer)",
            "mcp": {"url": "/mcp", "transporte": "HTTP JSON-RPC 2.0 (Streamable HTTP)"},
            "openapi": "/conector/openapi.json",
            "herramientas": esquemaherramientas(),
        }
    )


async def servir_voz(request: web.Request) -> web.FileResponse:
    nombre = request.match_info["archivo"]
    if ".." in nombre or "/" in nombre:
        raise web.HTTPNotFound
    return web.FileResponse(voz.dir_cache / nombre)


async def canal_ws(request: web.Request) -> web.WebSocketResponse:
    ws = web.WebSocketResponse()
    await ws.prepare(request)
    NAVEGADORES.add(ws)
    try:
        async for _msg in ws:
            pass
    finally:
        NAVEGADORES.discard(ws)
    return ws


def crear_app() -> web.Application:
    app = web.Application(middlewares=[CorsWeb().middleware, AutorizacionConector(CLAVE_API).middleware])
    app["servicios"] = {
        "estado": estado,
        "api_estado_interno": estado_actual,
        "preguntar": preguntar,
        "alertas": alertas_recientes,
        "llamar": lambda destino: ejecutar_accion(
            {
                "tipo": "llamar" if destino in EXTENSIONES_INTERNAS else "llamar_numero",
                "destino": destino,
            }
        ),
        "avisar": lambda destino, mensaje: ejecutar_accion({"tipo": "avisar", "destino": destino, "mensaje": mensaje}),
    }
    app.router.add_get("/", pagina_inicio)
    app.router.add_get("/ws", canal_ws)
    app.router.add_post("/api/preguntar", api_preguntar)
    app.router.add_get("/api/estado", api_estado)
    app.router.add_get("/voz/{archivo}", servir_voz)
    app.router.add_post("/mcp", manejar_mcp)
    app.router.add_get("/conector/openapi.json", conector_openapi)
    app.router.add_get("/conector/capacidades", conector_capacidades)
    app.router.add_get("/conector/estado", conector_estado)
    app.router.add_post("/conector/preguntar", conector_preguntar)
    app.router.add_post("/conector/llamar", conector_llamar)
    app.router.add_post("/conector/avisar", conector_avisar)
    app.router.add_get("/conector/alertas", conector_alertas)
    return app


async def main() -> None:
    corredor = web.AppRunner(crear_app())
    await corredor.setup()
    sitio = web.TCPSite(corredor, "0.0.0.0", PUERTO)  # noqa: S104 (servicio LAN de confianza)
    await sitio.start()
    log.info("ANUBIS despierto. Panel: http://0.0.0.0:%d", PUERTO)

    await asyncio.gather(tarea_ami(), tarea_voipguard())


if __name__ == "__main__":
    asyncio.run(main())
