# Centralita VoIP propia — llamadas por WiFi y a números de chip/SIM

Sistema de telefonía **100% autónomo, gratuito y sin proveedores externos**:

- **Llamadas por WiFi (gratis e ilimitadas):** todos tus teléfonos, tablets y PCs se conectan a tu propia centralita a través de tu router. Funciona en casa o en la oficina, sin depender de nadie.
- **Llamadas a números reales (chips/SIM):** un teléfono Android con tu SIM actúa de **pasarela GSM** dentro de tu red. Desde cualquier teléfono interno marcas el número completo y la llamada sale por esa SIM, usando tus minutos/saldo de siempre. Sin operadoras VoIP de por medio.
- **Llamadas entrantes:** cuando llaman a tu SIM, suenan todos los teléfonos internos.

## Arquitectura

```
                        ┌──────────────────────────────┐
                        │            ROUTER            │
                        │         (red WiFi)           │
                        └───┬─────────┬─────────┬──────┘
                            │         │         │
              ┌─────────────┘         │         └─────────────┐
              │                       │                       │
   ┌──────────┴──────────┐  ┌─────────┴──────────┐  ┌─────────┴──────────┐
   │  SERVIDOR CENTRALITA │  │ Teléfonos internos │  │  ANDROID con SIM   │
   │  Asterisk (Docker)   │  │ 100 101 102 103 104│  │  app gsm2sip       │
   │  PC viejo / Raspberry│  │ (app Linphone, etc)│  │  = pasarela GSM    │
   └─────────────────────┘  └────────────────────┘  └────────────────────┘
                                                          │
                                                    📶 red celular
                                              (llamadas a números reales)
```

## Qué necesitas

| Elemento | Para qué |
|---|---|
| Un PC viejo, Raspberry Pi, mini-PC o máquina Linux con **Docker** | Servir la centralita (encendida 24/7) |
| Tu router WiFi | Conectar todo en la misma red |
| Teléfonos/tablets/PCs | Con una app SIP gratuita ([Linphone](https://www.linphone.org/) o Zoiper) |
| Un Android con SIM (mejor uno viejo) + la app gratuita [gsm2sip](https://github.com/pulpoff/gsm2sip) | Pasarela para llamar a números reales |

## Instalación (3 comandos)

En el servidor (Debian, Ubuntu, Raspberry Pi OS…):

```bash
git clone https://github.com/SONOVISION-ANUBIS777/holosoma.git
cd holosoma/centralita-voip
sudo bash scripts/instalar.sh
```

El script instala Docker si falta, genera **claves seguras automáticas**, arranca la centralita y te imprime los datos de acceso de cada extensión.

## Cómo llamar

| Marcas | Qué pasa |
|---|---|
| `101` … `104` | Llamada interna por WiFi (gratis, ilimitada) |
| `*43` | Prueba de eco (comprobar que tu teléfono funciona) |
| `5512345678` (número completo, 7+ dígitos) | Sale por la SIM del Android → llamada real a un chip |
| Llamada entrante a tu SIM | Suena en todas las extensiones internas |

## Configurar los teléfonos internos

Guía paso a paso: **[docs/apps-telefonos.md](docs/apps-telefonos.md)**

## Configurar la pasarela GSM (SIM)

Guía paso a paso: **[docs/pasarela-gsm.md](docs/pasarela-gsm.md)**

## Extensiones por defecto

| Extensión | Usuario SIP | Uso |
|---|---|---|
| 100 – 104 | `100` … `104` | Teléfonos internos (puedes añadir más copiando el bloque en `asterisk/conf/pjsip.conf`) |
| gsm | `gsm` | La pasarela Android con SIM |

## VoIPGuard — monitor de extorsión (integrado)

Incluido como servicio adicional: analiza **automáticamente** las llamadas que pasan por la SIM (salientes y entrantes) buscando patrones de extorsión ("tenemos a tu hijo", "no cuelgues", "deposítame en Oxxo", falsas autoridades…).

- **Transcripción offline y gratis** con Vosk en español (nada sale de tu red).
- **Motor de riesgo** con 4 dimensiones (amenaza, aislamiento, extracción económica, autoridad/urgencia) y puntaje 0–100.
- **Panel web en vivo:** abre `http://IP-DEL-SERVIDOR:8080` desde cualquier navegador de casa. Muestra cada alerta con nivel (🟡 precaución / 🟠 alto / 🔴 crítico), patrones detectados y qué hacer.
- **Base SQLite** local (`extortion_detector.db`), mismo esquema que el proyecto VoIPGuard para Android.

Comprobación rápida del motor (en el servidor, dentro de `centralita-voip/`):

```bash
python3 voipguard/test_risk_engine.py
```

> **Privacidad:** las llamadas por la SIM se graban y transcriben **dentro de tu propio servidor**. Informa a los participantes de que la línea está monitorizada y revisa la legislación local si el uso no es doméstico.

## ANUBIS — asistente con voz real (guardián del sistema)

ANUBIS es el asistente propio de la centralita: **monitorea todo, habla y obedece**.

- **Voz real en español, offline y gratis** (sintetizador Piper): ANUBIS habla en el panel y **puede llamar a cualquiera de tus extensiones por teléfono y decirle el aviso**.
- **Monitoreo automático**: escucha los eventos de la centralita (llamadas, registros) y las alertas de VoIPGuard; anuncia por voz cuando detecta riesgo de extorsión.
- **Obedece peticiones** (por texto o micrófono del navegador):

| Dices | Hace |
|---|---|
| "¿cómo está el sistema?" | Resumen hablado: extensiones conectadas, llamadas, alertas |
| "dame las alertas" | Repite lo último detectado por VoIPGuard |
| "llama a la 101" | Realiza la llamada y habla por el teléfono |
| "avisa a la 100: ya llegó la comida" | Llama a la 100 y dice el mensaje con voz real |
| "silencio" / "activa el sonido" | Controla los anuncios |

- **Panel propio:** `http://IP-DEL-SERVIDOR:8081` — con botón de micrófono (reconocimiento de voz del navegador) y respuestas habladas.

Su cerebro funciona 100% local con reglas en español. Si quieres conversación libre, instala [Ollama](https://ollama.com) (IA local, gratis) en el servidor y ANUBIS podrá usarla sin ningún proveedor externo.

### Conector universal para otras IA

ANUBIS incluye un conector con los dos estándares que cualquier IA entiende, con clave API:

- **MCP** en `http://IP:8081/mcp` (Claude, Cursor, y cualquier cliente MCP)
- **OpenAPI 3.1** en `http://IP:8081/conector/openapi.json` (ChatGPT, GPTs y frameworks)
- **Capacidades JSON** en `http://IP:8081/conector/capacidades` (cualquier otra IA o script)

Herramientas que la IA externa puede usar: `estado_sistema`, `alertas_recientes`, `preguntar_anubis`, `hacer_llamada` (extensión o número real por SIM) y `avisar_extension` (voz real por teléfono). Guía completa: **[docs/conector-ia.md](docs/conector-ia.md)**

## Seguridad

- Todo funciona **solo dentro de tu red local**. **No abras el puerto 5060 ni los puertos RTP en el router** hacia internet.
- Si quieres llamar desde fuera de casa, usa una **VPN** (WireGuard o Tailscale, gratis) para entrar a tu red primero.
- Las claves se generan aleatorias al instalar; cámbialas cuando quieras editando `asterisk/conf/pjsip.conf` y ejecutando `docker compose restart`.

## Coste real

- **Llamadas por WiFi entre tus dispositivos:** $0 para siempre.
- **Llamadas a números reales:** consumen los minutos/saldo de la SIM del Android (es tu propia línea celular; ninguna red móvil regala llamadas gratis a terceros, y evitar ese costo exigiría un proveedor externo).

## Aviso importante

Algunas operadoras móviles **prohíben el uso de pasarelas GSM** en sus términos de servicio y podrían bloquear la SIM si detectan uso masivo. Para uso personal/familiar normal no suele haber problema, pero úsalo con criterio.
