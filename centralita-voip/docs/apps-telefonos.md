# Conectar teléfonos internos por WiFi

Cada teléfono/tablet/PC de la casa será una **extensión** (100 a 104). Las llamadas entre ellos son gratis e ilimitadas, salen y entran por tu router.

## 1. Instala una app SIP (gratis)

| Plataforma | App recomendada |
|---|---|
| Android | **Linphone** (Google Play / F-Droid) o Zoiper |
| iPhone/iPad | **Linphone** o Zoiper (App Store) |
| Windows / Linux / Mac | **Linphone** (linphone.org) |

## 2. Datos de conexión (iguales en todas las apps)

Al crear la cuenta SIP en la app, pon:

| Campo | Valor |
|---|---|
| Usuario / SIP ID | el número de extensión, ej. `100` |
| Contraseña | la clave que imprimió `scripts/instalar.sh` |
| Dominio / Servidor SIP | la **IP de la centralita**, ej. `192.168.1.10` |
| Puerto | `5060` |
| Transporte | **UDP** |

> La IP del servidor te la mostró el instalador. Para verla otra vez: `hostname -I` en el servidor.

## 3. Comprueba que funciona

1. En la app marca **`*43`** → debe escucharse tu propia voz (prueba de eco).
2. En otro teléfono registrado (ej. extensión 101) márcalo desde el tuyo: **`101`**.

## 4. Consejos

- **Un teléfono viejo puede quedarse fijo** como extensión de casa, siempre enchufado.
- En la app activa "iniciar al arrancar" para que siempre esté registrada.
- Si un WiFi es inestable, acércalo al router; las llamadas por WiFi necesitan buena señal.
- ¿Necesitas más extensiones? Copia un bloque en `asterisk/conf/pjsip.conf`, cambia el número y ejecuta `docker compose restart`.
