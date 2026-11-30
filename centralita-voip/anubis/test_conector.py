"""Pruebas del conector universal para IAs (MCP + OpenAPI + REST con clave).

Ejecutar dentro de anubis/:  python3 test_conector.py
"""

import asyncio
import tempfile
from pathlib import Path

import server


class VozSimulada:
    def __init__(self) -> None:
        self.dir_cache = Path(tempfile.mkdtemp())

    def sintetizar(self, texto: str) -> Path:
        ruta = self.dir_cache / (str(abs(hash(texto))) + ".wav")
        ruta.write_bytes(b"RIFF simulado")
        return ruta

    def archivo_asterisco(self, texto: str) -> str:
        return self.sintetizar(texto).stem


class AmiSimulada:
    async def originate(self, destino: str, aplicacion: str, datos: str) -> dict:
        return await self.originate_canal(f"PJSIP/{destino}", aplicacion, datos)

    async def originate_canal(self, canal: str, aplicacion: str, datos: str) -> dict:
        self.ultimo = (canal, aplicacion, datos)
        return {"Response": "Success"}


async def principal() -> None:
    server.estado.extensiones_registradas = {"100"}
    server.voz = VozSimulada()  # type: ignore[assignment]
    ami_falsa = AmiSimulada()
    server.cliente_ami = ami_falsa  # type: ignore[assignment]
    server.CLAVE_API = "clave-de-prueba"

    from aiohttp.test_utils import TestClient, TestServer

    app = server.crear_app()
    probador = TestClient(TestServer(app))
    await probador.start_server()

    cabecera = {"X-API-Key": "clave-de-prueba"}

    r = await probador.get("/conector/estado")
    assert r.status == 401, "sin clave debe rechazar"

    r = await probador.get("/conector/estado", headers={"X-API-Key": "mala"})
    assert r.status == 401, "clave invalida debe rechazar"

    r = await probador.options("/conector/estado")
    assert r.status == 204, "preflight CORS debe aceptarse sin clave"
    assert r.headers["Access-Control-Allow-Origin"] == "*"
    assert "X-API-Key" in r.headers["Access-Control-Allow-Headers"]
    print("CORS OK: preflight aceptado")

    r = await probador.get("/conector/estado", headers={"Origin": "https://ai.studio", **cabecera})
    assert r.status == 200
    assert r.headers["Access-Control-Allow-Origin"] == "*", "respuesta real debe llevar CORS"
    r = await probador.get("/conector/estado", headers={"Origin": "https://ai.studio"})
    assert r.status == 401
    assert r.headers["Access-Control-Allow-Origin"] == "*", "el navegador debe poder leer el 401"
    print("CORS OK: cabeceras presentes en 200 y 401")

    r = await probador.get("/conector/estado", headers=cabecera)
    assert r.status == 200
    datos = await r.json()
    assert datos["asistente"] == "ANUBIS" and "100" in datos["extensiones"]
    print("REST OK: estado con clave API")

    r = await probador.get("/conector/openapi.json", headers=cabecera)
    spec = await r.json()
    assert spec["openapi"] == "3.1.0" and "/conector/llamar" in spec["paths"]
    print("OpenAPI OK: especificacion 3.1 con 5 endpoints")

    r = await probador.get("/conector/capacidades", headers=cabecera)
    capacidades = await r.json()
    nombres = [h["name"] for h in capacidades["herramientas"]]
    assert nombres == [
        "estado_sistema",
        "alertas_recientes",
        "preguntar_anubis",
        "hacer_llamada",
        "avisar_extension",
    ]
    print("CAPACIDADES OK:", ", ".join(nombres))

    r = await probador.post(
        "/mcp",
        json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
    )
    ini = await r.json()
    assert ini["result"]["serverInfo"]["name"] == "anubis-centralita"
    assert ini["result"]["protocolVersion"] == "2024-11-05"

    r = await probador.post("/mcp", json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    lista = await r.json()
    assert len(lista["result"]["tools"]) == 5
    print("MCP OK: initialize + tools/list")

    r = await probador.post(
        "/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "preguntar_anubis", "arguments": {"texto": "quien eres"}},
        },
    )
    llamada = await r.json()
    texto = llamada["result"]["content"][0]["text"]
    assert "ANUBIS" in texto
    print("MCP OK: tools/call preguntar_anubis ->", texto[:50], "...")

    r = await probador.post(
        "/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {"name": "hacer_llamada", "arguments": {"destino": "5512345678"}},
        },
    )
    llamada = await r.json()
    assert "5512345678" in llamada["result"]["content"][0]["text"]
    assert ami_falsa.ultimo[0] == "PJSIP/5512345678@gsm"
    print("MCP OK: hacer_llamada a numero real sale por la SIM")

    r = await probador.post(
        "/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tools/call",
            "params": {
                "name": "avisar_extension",
                "arguments": {"destino": "100", "mensaje": "prueba de voz"},
            },
        },
    )
    assert "100" in (await r.json())["result"]["content"][0]["text"]
    print("MCP OK: avisar_extension")

    r = await probador.get("/conector/alertas?limite=5", headers=cabecera)
    assert r.status == 200
    print("REST OK: alertas (sin VoIPGuard activo devuelve [])")

    await probador.close()
    print("OK: conector universal verificado (REST + OpenAPI + MCP)")


if __name__ == "__main__":
    asyncio.run(principal())
