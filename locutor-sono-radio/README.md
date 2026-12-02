# SONOVOX — El Locutor de Sono Radio (SonoVision)

Artefacto **de un solo archivo** (`index.html`): el locutor virtual de tu app web, con
energía explosiva, iniciativa propia y una sola pasión: promocionar **SONO RADIO de SonoVision**.

**100 % real y 100 % local. Sin API keys de terceros, sin simulaciones, sin servidores ajenos.**

## Qué hace (todo real, nada simulado)

| Capacidad | Cómo lo logra |
|---|---|
| Voz neural | Web Speech API del navegador (Chrome/Edge incluyen voces **neurales** gratis, sin API key) |
| Escucha por voz | Web Speech Recognition del navegador (micrófono real, español) |
| Jingles | Generados en vivo con Web Audio API (osciladores reales) |
| Memoria persistente | `localStorage`: recuerda tu nombre, visitas y ajustes de voz |
| Multiconversación | `BroadcastChannel`: varias pestañas/ventanas son oyentes de la misma sala; SONOVOX saluda y conversa con cada quien por su nombre |
| Iniciativa propia | Si guardas silencio, él solo lanza promos, datos del día o preguntas (pausable) |
| Adaptativo | Saluda según la hora, adapta respuestas a tu nombre, funciona en `file://`, `https://` o en tu red local |

## Cómo usarlo

1. **Descarga** `index.html` (botón *Download* / *Raw* en GitHub).
2. **Ábrelo con doble clic** en Chrome o Edge (mejor experiencia de voz).
3. Pídele cosas: «me llamo Ana», «háblame de Sono Radio», «pon un jingle», «llámame» (modo llamada por voz), «ayuda».

Para varias personas en la misma conversación: abre el archivo en varias pestañas o
compártelo en tu red local; cada pestaña entra a la sala y SONOVOX conversa con cada quien.

## Integrarlo a tu app web

Opción 1 — iframe (pegar en tu app):

```html
<iframe src="locutor/index.html" style="width:100%;height:640px;border:0;border-radius:16px"></iframe>
```

Opción 2 — copia el bloque `<script>` completo dentro de tu propia página
(no tiene dependencias externas, así que funciona donde lo pongas).

Opción 3 — **App de Google AI Studio (React/TypeScript):** usa el componente
[`SonovoxWidget.tsx`](./SonovoxWidget.tsx): copia su contenido y pégalo en tu app
(reemplaza el contenido de `App.tsx` o renderiza `<SonovoxWidget />`). Mismo cerebro:
voz neural sin API keys, micrófono, jingles, memoria y multiconversación.

## Requisitos

- Un navegador moderno (Chrome/Edge recomendado por tener voces neurales y reconocimiento en español).
- Nada más: sin cuentas, sin claves, sin instalar.

## Notas

- El reconocimiento de voz del navegador (Chrome/Edge) puede procesar el audio con el
  servicio de voz del propio navegador; la síntesis y todo lo demás corre 100 % en tu equipo.
- En Firefox no hay reconocimiento de voz: SONOVOX funciona por teclado (habla y memoria OK).
- El navegador bloquea el micrófono si la página viene por `https` mixto; en `file://`
  o en tu red local funciona normal tras dar permiso.
