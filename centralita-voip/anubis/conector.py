"""ANUBIS — conector universal para IAs externas.

Expone el sistema con dos estándares para que cualquier IA pueda conectar:

1. MCP (Model Context Protocol) en POST /mcp  (JSON-RPC 2.0).
2. OpenAPI 3.1 en GET /conector/openapi.json + endpoints REST con clave API.

Autenticación: cabecera X-API-Key (o Authorization: Bearer) con la clave
ANUBIS_API_KEY. Si no hay clave configurada, solo se permite 127.0.0.1.
"""

from __future__ import annotations

import json
import logging

from aiohttp import web

log = logging.getLogger("anubis.conector")

VERSION_PROTOCOLO_MCP = "2024-11-05"


def esquemaherramientas() -> list[dict]:
    return [
        {
            "name": "estado_sistema",
            "description": (
                "Estado actual de la centralita VoIP: extensiones conectadas, "
                "llamadas en curso, alertas de extorsión recibidas y nivel máximo."
            ),
            "inputSchema": {"type": "object", "properties": {}, "required": []},
        },
        {
            "name": "alertas_recientes",
            "description": "Últimas alertas de extorsión detectadas por VoIPGuard.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "limite": {
                        "type": "integer",
                        "description": "Cuántas alertas devolver (1-100).",
                        "default": 20,
                    }
                },
                "required": [],
            },
        },
        {
            "name": "preguntar_anubis",
            "description": (
                "Hazle una pregunta o petición a ANUBIS en español. Entiende: estado, "
                "alertas, ayuda, llama a la 101, avisa a la 100: mensaje, silencio, etc."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {"texto": {"type": "string", "description": "Pregunta o petición en español."}},
                "required": ["texto"],
            },
        },
        {
            "name": "hacer_llamada",
            "description": (
                "Realiza una llamada real. destino puede ser una extensión interna "
                "(100-104) o un número de teléfono (sale por la SIM vía GSM)."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "destino": {"type": "string", "description": "Extensión (100-104) o número de teléfono."}
                },
                "required": ["destino"],
            },
        },
        {
            "name": "avisar_extension",
            "description": ("Llama a una extensión interna y ANUBIS dice el mensaje con voz real por teléfono."),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "destino": {"type": "string", "description": "Extensión interna (100-104)."},
                    "mensaje": {"type": "string", "description": "Texto que ANUBIS dirá por teléfono."},
                },
                "required": ["destino", "mensaje"],
            },
        },
    ]


def especificacion_openapi(base_url: str) -> dict:
    respuesta_preguntar = {
        "type": "object",
        "properties": {
            "texto": {"type": "string"},
            "audio": {"type": "string", "nullable": True},
        },
    }
    error = {"type": "object", "properties": {"error": {"type": "string"}}}

    def operacion(resumen: str, esquema: dict, metodo: str = "post") -> dict:
        cuerpo: dict = {
            "summary": resumen,
            "responses": {
                "200": {"description": "OK", "content": {"application/json": {"schema": esquema}}},
                "401": {"description": "Clave API inválida", "content": {"application/json": {"schema": error}}},
            },
            "security": [{"ClaveApi": []}],
        }
        if metodo == "post":
            cuerpo["requestBody"] = {
                "required": True,
                "content": {"application/json": {"schema": esquema}},
            }
        return cuerpo

    return {
        "openapi": "3.1.0",
        "info": {
            "title": "ANUBIS — Conector de la centralita VoIP",
            "version": "1.0.0",
            "description": (
                "Conector universal para IAs: estado del sistema, alertas de extorsión, "
                "conversación con ANUBIS, llamadas y avisos con voz real."
            ),
        },
        "servers": [{"url": base_url}],
        "components": {
            "securitySchemes": {
                "ClaveApi": {
                    "type": "apiKey",
                    "in": "header",
                    "name": "X-API-Key",
                }
            }
        },
        "paths": {
            "/conector/estado": {"get": operacion("Estado actual del sistema", {"type": "object"}, "get")},
            "/conector/preguntar": {"post": operacion("Preguntar a ANUBIS", respuesta_preguntar)},
            "/conector/llamar": {
                "post": operacion(
                    "Hacer una llamada (extensión o número real por SIM)",
                    {
                        "type": "object",
                        "properties": {"destino": {"type": "string"}},
                        "required": ["destino"],
                    },
                )
            },
            "/conector/avisar": {
                "post": operacion(
                    "Llamar a una extensión y decir un mensaje con voz real",
                    {
                        "type": "object",
                        "properties": {
                            "destino": {"type": "string"},
                            "mensaje": {"type": "string"},
                        },
                        "required": ["destino", "mensaje"],
                    },
                )
            },
            "/conector/alertas": {"get": operacion("Alertas recientes de extorsión", {"type": "object"}, "get")},
        },
    }


PREFIJOS_CONECTOR = ("/conector", "/mcp")


class CorsWeb:
    """Permite que apps web en otros dominios (p. ej. una app de Gemini en
    Google AI Studio) llamen al conector desde el navegador."""

    @web.middleware
    async def middleware(self, request: web.Request, handler: object) -> web.StreamResponse:
        if not request.path.startswith(PREFIJOS_CONECTOR):
            return await handler(request)  # type: ignore[operator]
        if request.method == "OPTIONS":
            respuesta: web.StreamResponse = web.Response(status=204)
        else:
            respuesta = await handler(request)  # type: ignore[operator]
        respuesta.headers["Access-Control-Allow-Origin"] = "*"
        respuesta.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
        respuesta.headers["Access-Control-Allow-Headers"] = "Content-Type, X-API-Key, Authorization"
        respuesta.headers["Access-Control-Max-Age"] = "86400"
        return respuesta


class AutorizacionConector:
    def __init__(self, clave: str) -> None:
        self.clave = clave

    @web.middleware
    async def middleware(self, request: web.Request, handler: object) -> web.StreamResponse:
        if not request.path.startswith("/conector"):
            return await handler(request)  # type: ignore[operator]
        if not self.clave:
            peer = request.remote or ""
            if peer not in ("127.0.0.1", "::1"):
                return web.json_response({"error": "Configura ANUBIS_API_KEY para acceso remoto"}, status=401)
        else:
            entregada = request.headers.get("X-API-Key", "").removeprefix("Bearer ")
            if entregada != self.clave:
                return web.json_response({"error": "Clave API inválida"}, status=401)
        return await handler(request)  # type: ignore[operator]


async def llamar_herramienta(nombre: str, argumentos: dict, servicios: dict) -> dict:
    texto = ""

    if nombre == "estado_sistema":
        resultado = await servicios["api_estado_interno"]()
        texto = json.dumps(resultado, ensure_ascii=False)
    elif nombre == "alertas_recientes":
        limite = max(1, min(100, int(argumentos.get("limite", 20))))
        texto = json.dumps(await servicios["alertas"](limite), ensure_ascii=False)
    elif nombre == "preguntar_anubis":
        r = await servicios["preguntar"](str(argumentos.get("texto", "")))
        texto = json.dumps(r, ensure_ascii=False)
    elif nombre == "hacer_llamada":
        destino = str(argumentos.get("destino", "")).strip()
        if not destino:
            texto = "Falta el destino."
        else:
            texto = await servicios["llamar"](destino)
    elif nombre == "avisar_extension":
        destino = str(argumentos.get("destino", "")).strip()
        mensaje = str(argumentos.get("mensaje", "")).strip()
        if not destino or not mensaje:
            texto = "Faltan destino o mensaje."
        else:
            texto = await servicios["avisar"](destino, mensaje)
    else:
        texto = f"Herramienta desconocida: {nombre}"

    return {"content": [{"type": "text", "text": texto}]}


async def manejar_mcp(request: web.Request) -> web.Response:
    try:
        peticion = await request.json()
    except Exception:
        return web.json_response(
            {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "JSON inválido"}},
            status=400,
        )

    metodo = peticion.get("method", "")
    identificador = peticion.get("id")
    servicios = request.app["servicios"]

    if metodo == "initialize":
        return web.json_response(
            {
                "jsonrpc": "2.0",
                "id": identificador,
                "result": {
                    "protocolVersion": VERSION_PROTOCOLO_MCP,
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "anubis-centralita", "version": "1.0.0"},
                },
            }
        )

    if metodo == "notifications/initialized":
        return web.Response(status=202)

    if metodo == "tools/list":
        return web.json_response({"jsonrpc": "2.0", "id": identificador, "result": {"tools": esquemaherramientas()}})

    if metodo == "tools/call":
        argumentos = peticion.get("params", {}).get("arguments", {})
        nombre = peticion.get("params", {}).get("name", "")
        try:
            resultado = await llamar_herramienta(nombre, argumentos, servicios)
            return web.json_response({"jsonrpc": "2.0", "id": identificador, "result": resultado})
        except Exception as exc:
            log.exception("Error en tools/call %s", nombre)
            return web.json_response(
                {
                    "jsonrpc": "2.0",
                    "id": identificador,
                    "error": {"code": -32603, "message": str(exc)},
                }
            )

    return web.json_response(
        {
            "jsonrpc": "2.0",
            "id": identificador,
            "error": {"code": -32601, "message": f"Método no encontrado: {metodo}"},
        },
        status=404,
    )
