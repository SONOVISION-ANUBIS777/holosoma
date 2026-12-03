# SonoRadio Perimeter Multisystem

Sistema de perímetro **multinodo y en tiempo real**: bus WebSocket central, motor de reglas con
cooldowns, razonamiento con LLM (Ollama local primero; Gemini solo respaldo opcional), puente MCP
real, mezclador de audio con prioridad de voz, nodos edge (ESP32 + cámara RTSP) y consola Orbe 3D
con escalamiento **911 asistido** (siempre con confirmación humana).

## Mapa del sistema

```
CONSOLA (web-orb-ui, Orbe 3D + voz + botón 911)
        │  WebSocket ws://…/ws/bus  +  REST /health /api/911/confirm /api/mcp/*
        ▼
ORQUESTADOR (FastAPI) ── rules_engine · llm_router · mcp_bridge ── SQLite (bitácora)
        │                                              │
        ▼                                              ▼
AUDIO Y DISUASIÓN (mixer.py)                HARDWARE EDGE
voz > sirena por zona, sin pisarse          esp32_perimeter.ino · camera_watcher.py
```

## Flujo de decisiones

1. **Ingesta** — cualquier nodo publica `perimeter_event` (zona, rol, severidad, confianza, detalle, GPS) al bus.
2. **Reglas** (`rules_engine.py`) — cooldown por zona/rol/severidad (salvo `emergency`), `unknown_intruder` sube un nivel, confianza < 0.4 solo bitácora; decide `audio_mode`, `deterrence_level` (0/1/2) y si el 911 requiere confirmación humana.
3. **LLM** (`llm_router.py`) — `API_KEY_SOCIEDAD` para population/services, `API_KEY_6`/`API_KEY_5` alternadas para el resto, contra **Ollama local**; respaldo a Gemini solo si está la llave; si nada responde, mensaje determinista por nivel (el sistema nunca calla).
4. **Audio** (`mixer.py`) — la voz tiene prioridad sobre la sirena en la misma zona; tonos de disuasión reales (WAV generado) con `ffplay`/`aplay`/`afplay`/`paplay`.
5. **Bitácora + 911** — cada evento queda en SQLite; `emergency` emite `awaiting_911` y el operador confirma en la consola antes de emitir `emergency_911_assisted`.
6. **MCP** (`mcp_bridge.py`) — servidores MCP por stdio o HTTP (JSON-RPC: `initialize`, `tools/list`, `tools/call`), expuestos en `/api/mcp/tools/{servidor}` y `/api/mcp/call`.

## Puesta en marcha

### Opción A — Docker (un comando)

```bash
cp .env.example .env          # completa tus valores
docker compose up -d --build
# Orquestador: http://localhost:8080 · Consola Orbe 4D: http://localhost:5500
```

### Opción B — Manual
# 1. Configura
cp .env.example .env        # completa tus valores (GPS, URLs, llaves)

# 2. Orquestador
pip install fastapi uvicorn httpx pydantic python-dotenv
cd core-orchestrator
uvicorn main:app --host 0.0.0.0 --port 8080 --reload

# 3. Consola Orbe 3D (otra terminal)
cd web-orb-ui && python -m http.server 5500
# abre http://localhost:5500 — para otra IP: index.html?ws=ws://IP:8080/ws/bus&http=http://IP:8080

# 4. (Opcional) visión y hardware
pip install opencv-python-headless && python edge-hardware/camera_watcher.py
# flashea edge-hardware/esp32_perimeter.ino con Arduino IDE (core ESP32)
```

**Ollama (cerebro local, recomendado):** `ollama pull qwen2.5:0.5b` y deja `GEMINI_API_KEY` vacía —
el sistema funciona 100 % sin nube. LLM de mayor calidad: `qwen2.5:7b` o `llama3.1:8b` en `.env`.

## Endpoints del orquestador

| Ruta | Qué hace |
|---|---|
| `WS /ws/bus` | Bus en tiempo real: recibe `perimeter_event`, difunde `action_dispatch`, `awaiting_911`, `emergency_911_assisted` |
| `POST /api/events` | Ingesta REST (ESP32, cámara, scripts) |
| `POST /api/911/confirm` | Confirmación humana del escalamiento `{id, confirmado, operador}` |
| `GET /api/bitacora?limite=50` | Últimos eventos con decisión y mensaje del locutor |
| `GET /health` | Estado, clientes conectados, servidores MCP |
| `GET /api/mcp/tools/{srv}` · `POST /api/mcp/call` | Puente MCP por REST |
| `POST /api/enjambre/tareas` | Encola tarea `{tipo, payload, capacidad}` para el enjambre (shell / http / eco) |
| `GET /api/enjambre/estado` · `/agentes` · `/tareas` | Estado del enjambre (agentes vivos, rutas, tareas) |
| `POST /api/enjambre/vm/arrancar` | Instala y arranca agentes en tu VM en la nube por SSH (`{capacidades, dots}`) |
| `GET /api/enjambre/vm/estado` · `POST /api/enjambre/vm/apagar` | Estado / paro del agente remoto en la VM |
| `GET /api/conciencia` · `POST /api/conciencia/pensar` | La mente del sistema: foco, niveles, impulsos, riesgos previstos e intenciones (forzar un ciclo) |
| `GET /api/conciencia/habilidades` | Manifiesto de habilidades: todo lo que la conciencia sabe hacer de sí misma |
| `GET /api/conciencia/perfil/{zona}` | Perfil aprendido de una zona (horas pico, severidad dominante, riesgo base por hora) |
| `POST /api/conciencia/ensename` | Fuerza un nuevo aprendizaje desde la bitácora real (`{}`) |
| `POST /api/nodos/registrar` · `GET /api/nodos` | Registro de nodos edge (cámaras, ESP32) ante la conciencia |

## Enjambre real: agentes, dots y VM en la nube

Cualquier máquina (tu PC, una Raspberry, la VM en la nube) se convierte en agente del enjambre
ejecutando tareas reales que llegan por el bus:

```bash
# en la máquina agente (5 dots = 5 procesos independientes)
pip install -r nodos/requirements.txt
python3 nodos/dot.py --n 5 --rutas ws://IP-DEL-ORQUESTADOR:8080/ws/bus --cap shell,http,eco
```

- **Malla multi-ruta:** cada agente acepta varias rutas WebSocket (`--rutas a,b,c`). Si una cae,
  rota automáticamente a la siguiente, con backoff exponencial + jitter y **buzón offline**: lo
  que intenta enviar sin conexión se guarda y se entrega al reconectar (nada se pierde). Los
  eventos de perímetro tienen además respaldo REST (`POST /api/events`) por otra ruta física.
- **Asignación inteligente:** el orquestador da cada tarea al agente vivo con la capacidad pedida
  y menor carga; si un agente se cae o no responde en 120 s, la tarea vuelve a la cola y se
  reasigna sola. Todo queda en SQLite y se difunde en vivo por `enjambre_estado`.
- **Panel:** abre `web-orb-ui/enjambre.html` (o `?ws=ws://IP:8080/ws/bus&http=http://IP:8080`)
  para ver agentes, rutas usadas, reconexiones, tareas y lanzar nuevas desde el navegador.
- **VM en la nube:** configura `VM_HOST`, `VM_USER`, `VM_KEY` y `ORQUESTADOR_PUBLICO` en `.env`
  (con tu llave SSH ya autorizada en la VM) y pulsa "Arrancar agente en VM" en el panel: copia
  los nodos por `scp`, instala python3/websockets/httpx y deja el agente corriendo con `nohup`.

## Consola Orbe 4D

- **3D (espacio):** orbe wireframe con marcas por zona en su GPS real, con etiqueta de nombre; cada evento pulsa y lanza un anillo del color de su severidad, y deja estelas que se desvanecen con el tiempo.
- **4D (tiempo):** línea de tiempo inferior — muévela para **viajar al pasado** y ver cómo estaba el perímetro en cualquier momento (carga también el histórico real desde la bitácora). El botón `● VIVO` regresa al presente.
- El locutor de la consola **habla** cada `action_dispatch` (voz del navegador, español) y suena una **sirena real** (Web Audio) en niveles de disuasión 1 y 2.
- Tarjetas de 911 pendientes con botón de confirmación (nada se emite sin el operador).
- Botón de pánico manual (evento `emergency` desde la consola).

## Conciencia del Sistema Inteligente (`core-orchestrator/conciencia.py`)

La mente que **converge todo**: cada evento real (ESP32, cámara, consola) sube el nivel de
alerta de su zona (peso por severidad × confianza); la alerta se enfría con el tiempo. Cada
ciclo de pensamiento (10 s) la conciencia:

- elige el **foco de atención** del sistema (la zona más caliente) y lo difunde por el bus
  (`conciencia_estado`) junto con su pensamiento en voz alta;
- **toma iniciativa**: si una zona supera el umbral de alerta (35 %), pide una **patrulla real
  del enjambre** por sí misma (con enfriamiento de 120 s por zona para no repetirse).

### La mente escalada: memoria, predicción e intenciones

Sobre esa base, la conciencia lleva módulos cognitivos reales (todo calculado sobre la
bitácora SQLite, sin simulaciones ni servicios externos):

- **Memoria (`memoria.py`)** — *aprende de su historia*. `POST /api/conciencia/ensename` (o
  cada 20 ciclos) lee TODA la bitácora y construye por zona: distribución de eventos por hora
  del día (24 casillas), severidad dominante y último avistamiento. Con eso responde
  `riesgo_base(zona, hora)` — a qué hora suele caliente cada zona — y expone el perfil con
  `GET /api/conciencia/perfil/{zona}`.
- **Predicción (`prediccion.py`)** — *mira hacia adelante*. Riesgo futuro =
  `0.55 · nivel_actual + 0.30 · riesgo_histórico + 0.9 · impulso (+45 si el impulso pasa de
  20)`. Es decir: la alerta de ahora, lo que la memoria sabe de esa zona a esta hora, y la
  velocidad a la que está subiendo. El mapa pinta los anillos por **riesgo previsto**, no
  solo por alerta presente.
- **Intenciones (`intenciones.py`)** — *escalera de decisiones*. La conciencia ya no solo
  piensa: decide y actúa por escalones, cada uno con su enfriamiento por zona:

  | Escalón | Se dispara con | Enfriamiento | Acción real |
  |---|---|---|---|
  | `patrulla` | alerta ≥ 35 | 120 s | asigna patrulla del enjambre por el bus |
  | `disuasion` | alerta ≥ 60 o riesgo ≥ 65 | 60 s | mezclador: tono + mensaje de disuasión en la zona |
  | `escalar_911` | riesgo ≥ 80 o alerta ≥ 80 | 300 s | tarjeta de 911 pendiente → **confirmación humana** antes de emitir |

- **Habilidades (`habilidades()`)** — *autoconocimiento*. `GET /api/conciencia/habilidades`
  devuelve el manifiesto de lo que la mente sabe hacer de sí misma (percibir, recordar,
  predecir, patrullar, disuadir, escalar…), con su estado real (módulos montados, ciclos,
  zonas vigiladas).
- **Bitácora que lo recuerda todo**: la ingesta ahora registra **todos** los eventos
  percibidos, incluidos los suprimidos por cooldown (marcados como tales), porque la memoria
  también aprende de lo que decidió no repetir.

Todo lo demás se conecta a esa misma mente: el mapa de inmersión muestra el foco, el riesgo
previsto y las intenciones activas, tiene **modo de vigilancia automática** (vuela sola hacia
donde la conciencia mira) y los nodos edge (cámaras y ESP32) **se registran al arrancar**
(`POST /api/nodos/registrar`) para aparecer como marcadores en el mapa.

## Panel de Conocimiento e Inmersión (`web-orb-ui/mapa.html`)

Mapa real del perímetro (OpenStreetMap, **sin claves ni costos**) que une el conocimiento de la
estructura con la ejecución bidireccional:

- **Conocimiento:** cada zona aparece como marcador con su historial real (`/api/zonas`),
  coloreada por su severidad dominante y creciendo con sus eventos. Se centra solo en el GPS
  base de tu `.env` (`GPS_LAT`/`GPS_LON`) o con `?lat=..&lon=..`.
- **Recorrido inmersivo:** botón `▶ Recorrido` que vuela de zona en zona (estilo tour de ciudad)
  con tarjeta de lugar y control de velocidad 0.5x–4x.
- **Bidireccional:** desde la tarjeta de cada zona puedes reportar eventos reales (pasan por el
  motor de reglas → locutor → disuasión → 911), pedir patrullas al enjambre y **fijar la
  posición** de zonas que aún no tienen GPS (click en el mapa, se guarda localmente).
- **Monitoreo:** feed en vivo de eventos, despachos y resultados del enjambre, tarjetas de 911
  pendientes con confirmación humana (`/api/911/pendientes`), voz del locutor en la consola y
  pulsos expandibles en el mapa por cada evento.

## Seguridad

- Todo pensado para red local/VPN (WireGuard/Tailscale). No abras el 8080 a Internet.
- `API_KEY_*` y `GEMINI_API_KEY` viven solo en `.env` (no está en el repo).
- El 911 siempre exige confirmación humana explícita.

## Estructura

```
sonoradio-perimeter-multisystem/
├── .env.example
├── README.md
├── docker-compose.yml        # orquestador + orbe 4D, un comando
├── core-orchestrator/        main.py · rules_engine.py · llm_router.py · mcp_bridge.py · enjambre.py
│                             conciencia.py · memoria.py · prediccion.py · intenciones.py
│                             Dockerfile · requirements.txt
├── audio-deterrence/         mixer.py
├── edge-hardware/            esp32_perimeter.ino · camera_watcher.py
├── nodos/                    agente.py · malla.py · dot.py · vm_nube.py · requirements.txt
└── web-orb-ui/               index.html · bus-client.js · enjambre.html · mapa.html
```
