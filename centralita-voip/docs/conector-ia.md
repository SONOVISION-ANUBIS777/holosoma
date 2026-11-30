# Conectar cualquier IA a ANUBIS y a la centralita

ANUBIS expone un **conector universal** con los dos estándares que casi todas las IAs entienden. Con la clave API que imprimió `instalar.sh`, cualquier asistente (Claude, ChatGPT, Copilot, Gemini, agentes propios…) puede consultar y operar el sistema **sin código extra**.

## Tus datos de conexión

| Dato | Valor |
|---|---|
| Base | `http://IP-DEL-SERVIDOR:8081` |
| MCP | `http://IP-DEL-SERVIDOR:8081/mcp` |
| OpenAPI | `http://IP-DEL-SERVIDOR:8081/conector/openapi.json` |
| Clave API | la que imprimió `instalar.sh` (guardada en `.env` como `ANUBIS_API_CLAVE`) |
| Autenticación | cabecera `X-API-Key: TU_CLAVE` (también vale `Authorization: Bearer TU_CLAVE`) |

> La API de IA **solo debe usarse dentro de tu red local o por VPN**. No abras el puerto 8081 en el router.

## Herramientas disponibles

| Herramienta | Qué hace |
|---|---|
| `estado_sistema` | Extensiones conectadas, llamadas en curso, alertas y nivel máximo |
| `alertas_recientes` | Últimas alertas de extorsión detectadas por VoIPGuard |
| `preguntar_anubis` | Pregunta/petición en español; ANUBIS responde (y genera audio) |
| `hacer_llamada` | Llama a una extensión (100–104) o a un número real (sale por la SIM) |
| `avisar_extension` | Llama a una extensión y ANUBIS dice el mensaje con voz real |

## Opción A — IAs con soporte MCP (Claude Desktop, Claude Code, Cursor…)

Añade esto a la configuración MCP (en Claude Desktop: *Settings → Developer → Edit Config*):

```json
{
  "mcpServers": {
    "anubis": {
      "type": "streamable-http",
      "url": "http://192.168.1.10:8081/mcp",
      "headers": { "X-API-Key": "TU_CLAVE" }
    }
  }
}
```

La IA verá automáticamente las 5 herramientas y podrá usarlas ("¿qué alertas hay?", "llama a la 101").

## Opción B — IAs con plugins OpenAPI (ChatGPT, GPTs, muchos frameworks)

Dale a la IA la especificación: `http://IP:8081/conector/openapi.json` y tu clave. Ejemplo con curl:

```bash
curl -H "X-API-Key: TU_CLAVE" http://192.168.1.10:8081/conector/estado
curl -X POST -H "X-API-Key: TU_CLAVE" -H "Content-Type: application/json" \
  -d '{"texto": "estado del sistema"}' http://192.168.1.10:8081/conector/preguntar
curl -X POST -H "X-API-Key: TU_CLAVE" -H "Content-Type: application/json" \
  -d '{"destino": "101"}' http://192.168.1.10:8081/conector/llamar
curl -X POST -H "X-API-Key: TU_CLAVE" -H "Content-Type: application/json" \
  -d '{"destino": "100", "mensaje": "ya llegó la comida"}' http://192.168.1.10:8081/conector/avisar
curl -H "X-API-Key: TU_CLAVE" "http://192.168.1.10:8081/conector/alertas?limite=10"
```

## Opción C — Cualquier otra IA o script (sin soporte de estándares)

Dale a la IA la lista completa de capacidades y esquemas JSON:

```bash
curl -H "X-API-Key: TU_CLAVE" http://192.168.1.10:8081/conector/capacidades
```

Ese único JSON describe autenticación, endpoints y los argumentos de cada herramienta: con pegarlo en el prompt de la IA, cualquier modelo puede construir las llamadas sin error.

## Opción D — App web creada con Gemini (Google AI Studio)

Las apps de [Google AI Studio](https://ai.studio) son páginas web: pueden llamar al conector directamente desde el navegador con `fetch` (el servidor de ANUBIS ya acepta peticiones de otros dominios, CORS activado):

```javascript
const BASE = "http://192.168.1.10:8081";   // IP del servidor de la centralita en tu red
const CLAVE = "TU_CLAVE";

// Preguntar a ANUBIS (entiende: "llama a la 101", "¿qué alertas hay?", …)
const r = await fetch(`${BASE}/conector/preguntar`, {
  method: "POST",
  headers: { "Content-Type": "application/json", "X-API-Key": CLAVE },
  body: JSON.stringify({ texto: "llama a la 101" }),
});
const { texto, audio } = await r.json();

// Estado y alertas
await fetch(`${BASE}/conector/estado`, { headers: { "X-API-Key": CLAVE } });
await fetch(`${BASE}/conector/alertas`, { headers: { "X-API-Key": CLAVE } });
```

**Importante — mezcla HTTPS/HTTP:** las páginas de AI Studio se sirven por HTTPS y los navegadores bloquean las llamadas a direcciones `http://` locales (*mixed content*). Para que funcione de verdad:

1. **Descarga el código de tu app de Gemini** y ábrelo en tu red (guárdalo en el servidor de la centralita y sírvelo ahí, o simplemente abre el archivo HTML en un navegador de tu LAN).
2. Para usarlo desde fuera de casa, entra por VPN (Tailscale/WireGuard) y usa la IP del servidor dentro de la VPN.
3. La clave API nunca va dentro de una página pública: solo en apps que corran en tu propia red.

## Notas

- Si `ANUBIS_API_KEY` no está configurada, el conector solo acepta peticiones desde el propio servidor (127.0.0.1).
- Los errores devuelven JSON claro (`{"error": "..."}`) con código HTTP 400/401 para que la IA se autocorrija.
- Cambia la clave cuando quieras editando `.env` y ejecutando `docker compose restart anubis`.
