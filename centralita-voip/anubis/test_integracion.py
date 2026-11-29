"""Prueba de integración: cliente AMI contra servidor AMI simulado + API web."""

import asyncio
import tempfile
from pathlib import Path

import server
from ami import ClienteAmi, MonitorCentralita
from cerebro import EstadoSistema


async def servidor_ami_falso(lector, escritor):
    escritor.write(b"Asterisk Call Manager/1.3\r\n\r\n")
    await escritor.drain()
    while True:
        bloque = []
        while True:
            linea = await lector.readline()
            if linea in (b"\r\n", b"\n", b""):
                break
            bloque.append(linea.decode().strip())
        if not bloque:
            return
        texto = "\n".join(bloque)
        action_id = ""
        for linea_txt in bloque:
            if linea_txt.startswith("ActionID"):
                action_id = linea_txt.split()[-1]
        if "Action: Login" in texto:
            escritor.write(
                f"Response: Success\r\nActionID: {action_id}\r\nMessage: Authentication accepted\r\n\r\n".encode()
            )
            await escritor.drain()
            escritor.write(
                b"Event: ContactStatus\r\nContactStatus: Certified\r\nContact: 100/sip:100@192.168.1.30:5060\r\n\r\n"
            )
            await escritor.drain()
        elif "Action: Originate" in texto:
            escritor.write(
                f"Response: Success\r\nActionID: {action_id}\r\nMessage: Originate successfully queued\r\n\r\n".encode()
            )
            await escritor.drain()


class VozSimulada:
    """Sustituto de Voz para entornos sin sintetizador instalado."""

    def __init__(self) -> None:
        self.dir_cache = Path(tempfile.mkdtemp())

    def sintetizar(self, texto: str) -> Path:
        ruta = self.dir_cache / (str(abs(hash(texto))) + ".wav")
        ruta.write_bytes(b"RIFF simulado")
        return ruta

    def archivo_asterisco(self, texto: str) -> str:
        return self.sintetizar(texto).stem


async def principal() -> None:
    srv = await asyncio.start_server(servidor_ami_falso, "127.0.0.1", 15038)

    estado = EstadoSistema()
    monitor = MonitorCentralita(estado)
    cliente = ClienteAmi("127.0.0.1", 15038, "anubis", "clave-falsa", monitor.al_evento)
    tarea_ami = asyncio.create_task(cliente.conectar())
    for _ in range(30):
        await asyncio.sleep(0.1)
        if "100" in estado.extensiones_registradas:
            break
    assert "100" in estado.extensiones_registradas, "no detecto registro de extension 100"
    print("AMI OK: registro de la extension 100 detectado")

    server.estado = estado
    server.voz = VozSimulada()  # type: ignore[assignment]
    server.cliente_ami = cliente

    from aiohttp.test_utils import TestClient, TestServer

    probador = TestClient(TestServer(server.crear_app()))
    await probador.start_server()

    r = await probador.get("/")
    assert r.status == 200 and "ANUBIS" in (await r.text())
    r = await probador.get("/api/estado")
    e = await r.json()
    assert "100" in e["extensiones"] and e["silencio"] is False
    print("PANEL OK: panel y /api/estado responden")

    r = await probador.post("/api/preguntar", json={"texto": "¿cómo está el sistema?"})
    datos = await r.json()
    assert "100" in datos["texto"], datos["texto"]
    print("ESTADO OK:", datos["texto"][:70], "...")

    r = await probador.post("/api/preguntar", json={"texto": "ANUBIS llama a la 101"})
    datos = await r.json()
    assert "101" in datos["texto"], datos["texto"]
    print("ACCION OK:", datos["texto"])

    srv.close()
    tarea_ami.cancel()
    await probador.close()
    print("OK: integracion ANUBIS + AMI + panel verificada")


if __name__ == "__main__":
    asyncio.run(principal())
