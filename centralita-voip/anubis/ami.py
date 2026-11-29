"""ANUBIS — cliente Asterisk Manager Interface (AMI).

Mantiene a ANUBIS conectado a la centralita: escucha eventos (llamadas,
registros) y permite originate (llamar/avisar por teléfono).
"""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from cerebro import EstadoSistema

log = logging.getLogger("anubis.ami")

CallbackEventos = Callable[[dict], Awaitable[None]]


class ClienteAmi:
    def __init__(
        self,
        host: str,
        puerto: int,
        usuario: str,
        clave: str,
        al_evento: CallbackEventos | None = None,
    ) -> None:
        self.host = host
        self.puerto = puerto
        self.usuario = usuario
        self.clave = clave
        self.al_evento = al_evento
        self._lector: asyncio.StreamReader | None = None
        self._escritor: asyncio.StreamWriter | None = None
        self._pendientes: dict[str, asyncio.Future[dict]] = {}
        self._contador_accion = 0

    async def conectar(self) -> None:
        while True:
            if not await self._una_conexion():
                await asyncio.sleep(5)

    async def _una_conexion(self) -> bool:
        try:
            self._lector, self._escritor = await asyncio.open_connection(self.host, self.puerto)
            saludo = await self._lector.readline()
            log.info("AMI: %s", saludo.decode(errors="replace").strip())
            lector_tarea = asyncio.create_task(self._leer_eventos())
            respuesta = await self.accion({"Action": "Login", "Username": self.usuario, "Secret": self.clave})
            if respuesta.get("Response") != "Success":
                raise RuntimeError("login AMI rechazado")
            await self.accion({"Action": "Events", "Eventmask": "call,system"})
            log.info("AMI conectado a %s:%s", self.host, self.puerto)
            await lector_tarea
            return True
        except Exception as exc:
            log.warning("AMI desconectado (%s); reintentando en 5 s", exc)
            return False

    async def accion(self, pares: dict[str, str]) -> dict:
        if self._escritor is None:
            return {"Response": "Error", "Message": "sin conexión AMI"}
        self._contador_accion += 1
        action_id = f"anubis-{self._contador_accion}"
        pares = {**pares, "ActionID": action_id}
        mensaje = "".join(f"{k}: {v}\r\n" for k, v in pares.items()) + "\r\n"
        self._escritor.write(mensaje.encode())
        await self._escritor.drain()

        futuro: asyncio.Future[dict] = asyncio.get_running_loop().create_future()
        self._pendientes[action_id] = futuro
        try:
            return await asyncio.wait_for(futuro, timeout=10)
        except TimeoutError:
            return {"Response": "Error", "Message": "timeout AMI"}

    async def originate(self, destino: str, aplicacion: str, datos: str) -> dict:
        return await self.originate_canal(f"PJSIP/{destino}", aplicacion, datos)

    async def originate_canal(self, canal: str, aplicacion: str, datos: str) -> dict:
        return await self.accion(
            {
                "Action": "Originate",
                "Channel": canal,
                "Application": aplicacion,
                "Data": datos,
                "CallerID": "ANUBIS <199>",
                "Async": "true",
            }
        )

    async def _leer_eventos(self) -> None:
        assert self._lector is not None
        bloque: list[tuple[str, str]] = []
        while True:
            linea = await self._lector.readline()
            if not linea:
                raise ConnectionError("conexión AMI cerrada")
            texto = linea.decode(errors="replace").rstrip("\r\n")
            if texto == "":
                if bloque:
                    await self._despachar(bloque)
                    bloque = []
                continue
            if ":" in texto:
                clave, valor = texto.split(":", 1)
                bloque.append((clave.strip(), valor.strip()))

    async def _despachar(self, pares: list[tuple[str, str]]) -> None:
        evento = dict(pares)
        action_id = evento.get("ActionID", "")
        if action_id in self._pendientes:
            futuro = self._pendientes.pop(action_id)
            if not futuro.done():
                futuro.set_result(evento)
            return
        if "Event" in evento and self.al_evento is not None:
            try:
                await self.al_evento(evento)
            except Exception as exc:
                log.error("Error procesando evento %s: %s", evento.get("Event"), exc)


class MonitorCentralita:
    """Traduce eventos AMI a estado del sistema para el cerebro."""

    def __init__(self, estado: EstadoSistema) -> None:
        self.estado = estado
        self.canales: set[str] = set()

    async def al_evento(self, evento: dict) -> None:
        nombre = evento.get("Event", "")
        if nombre == "ContactStatus" and evento.get("ContactStatus") == "Certified":
            contacto = evento.get("Contact", "")
            for extension in ("100", "101", "102", "103", "104", "gsm"):
                aor = contacto.split("/")[0]
                if aor == extension or re.search(rf"[/:]{extension}@", contacto):
                    self.estado.extensiones_registradas.add(extension)
        elif nombre == "Newstate" and evento.get("ChannelStateDesc") == "Up":
            self.canales.add(evento.get("Uniqueid", ""))
        elif nombre == "Hangup":
            self.canales.discard(evento.get("Uniqueid", ""))
        self.estado.canales_activos = len(self.canales)
