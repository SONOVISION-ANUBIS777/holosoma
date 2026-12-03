"""Puente MCP real: servidores MCP por stdio o HTTP mediante JSON-RPC 2.0.

Implementa initialize / notifications/initialized / tools/list / tools/call.
Los servidores se declaran en MCP_SERVERS_JSON (ver .env.example).
"""

from __future__ import annotations

import asyncio
import json
import os
from typing import Any

import httpx

PROTOCOLO = "2024-11-05"
ID_CONTADOR = {"n": 0}


def _siguiente_id() -> int:
    ID_CONTADOR["n"] += 1
    return ID_CONTADOR["n"]


class ServidorStdio:
    def __init__(self, comando: list[str]) -> None:
        self.comando = comando
        self.proceso: asyncio.subprocess.Process | None = None

    async def _arrancar(self) -> asyncio.subprocess.Process:
        if self.proceso is None or self.proceso.returncode is not None:
            self.proceso = await asyncio.create_subprocess_exec(
                *self.comando,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )
        assert self.proceso.stdin is not None and self.proceso.stdout is not None
        return self.proceso

    async def peticion(self, cuerpo: dict[str, Any]) -> dict[str, Any]:
        proceso = await self._arrancar()
        assert proceso.stdin and proceso.stdout
        proceso.stdin.write((json.dumps(cuerpo) + "\n").encode())
        await proceso.stdin.drain()
        linea = await asyncio.wait_for(proceso.stdout.readline(), timeout=30)
        if not linea:
            raise RuntimeError("el servidor stdio cerró la salida")
        respuesta: dict[str, Any] = json.loads(linea)
        return respuesta

    async def cerrar(self) -> None:
        if self.proceso and self.proceso.returncode is None:
            self.proceso.terminate()
            self.proceso = None


class ServidorHttp:
    def __init__(self, url: str, cabeceras: dict[str, str] | None = None) -> None:
        self.url = url
        self.cabeceras = cabeceras or {}

    async def peticion(self, cuerpo: dict[str, Any]) -> dict[str, Any]:
        async with httpx.AsyncClient(timeout=30, headers=self.cabeceras) as cliente:
            r = await cliente.post(self.url, json=cuerpo)
            r.raise_for_status()
            salida: dict[str, Any] = r.json()
            return salida

    async def cerrar(self) -> None:
        return None


class PuenteMCP:
    def __init__(self, declaraciones: list[dict[str, Any]] | None = None) -> None:
        self.servidores: dict[str, ServidorStdio | ServidorHttp] = {}
        self.inicializados: set[str] = set()
        for decl in declaraciones or self._desde_entorno():
            nombre = str(decl.get("nombre", ""))
            if not nombre:
                continue
            if decl.get("transporte") == "http":
                self.servidores[nombre] = ServidorHttp(str(decl["url"]), decl.get("cabeceras"))
            else:
                self.servidores[nombre] = ServidorStdio([str(p) for p in decl.get("comando", [])])

    @staticmethod
    def _desde_entorno() -> list[dict[str, Any]]:
        bruto = os.environ.get("MCP_SERVERS_JSON", "[]")
        try:
            datos = json.loads(bruto)
            return [d for d in datos if isinstance(d, dict)]
        except Exception:
            return []

    async def _rpc(
        self, servidor: str, metodo: str, params: dict[str, Any] | None = None, notificacion: bool = False
    ) -> dict[str, Any]:
        canal = self.servidores[servidor]
        cuerpo: dict[str, Any] = {"jsonrpc": "2.0", "method": metodo}
        if params is not None:
            cuerpo["params"] = params
        if not notificacion:
            cuerpo["id"] = _siguiente_id()
        return await canal.peticion(cuerpo)

    async def inicializar(self, servidor: str) -> dict[str, Any]:
        if servidor not in self.servidores:
            raise KeyError(f"servidor MCP desconocido: {servidor}")
        respuesta = await self._rpc(
            servidor,
            "initialize",
            {
                "protocolVersion": PROTOCOLO,
                "capabilities": {},
                "clientInfo": {"name": "sonoradio-perimeter", "version": "1.0.0"},
            },
        )
        await self._rpc(servidor, "notifications/initialized", notificacion=True)
        self.inicializados.add(servidor)
        return respuesta

    async def listar_herramientas(self, servidor: str) -> list[dict[str, Any]]:
        if servidor not in self.inicializados:
            await self.inicializar(servidor)
        respuesta = await self._rpc(servidor, "tools/list")
        herramientas = respuesta.get("result", {}).get("tools", [])
        return [h for h in herramientas if isinstance(h, dict)]

    async def llamar(self, servidor: str, herramienta: str, argumentos: dict[str, Any]) -> Any:
        if servidor not in self.inicializados:
            await self.inicializar(servidor)
        respuesta = await self._rpc(servidor, "tools/call", {"name": herramienta, "arguments": argumentos})
        if "error" in respuesta:
            raise RuntimeError(f"MCP error: {respuesta['error']}")
        return respuesta.get("result", {})

    async def cerrar_todos(self) -> None:
        for canal in self.servidores.values():
            await canal.cerrar()
