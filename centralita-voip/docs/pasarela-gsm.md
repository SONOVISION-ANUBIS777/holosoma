# Pasarela GSM: llamar a números de chip/SIM con tu propia SIM

Para llamar a números reales **sin proveedores**, usamos un teléfono Android con tu SIM como **pasarela GSM**, con la app gratuita y de código abierto **[gsm2sip](https://github.com/pulpoff/gsm2sip)**.

```
Teléfono interno ──WiFi──> Centralita ──WiFi──> Android con SIM (gsm2sip) ──red celular──> número real
```

La llamada real sale por la línea de esa SIM: se consumen los minutos/saldo de siempre, **sin empresas intermedias**.

## 1. Prepara el Android

- Cualquier Android razonablemente moderno con tu SIM. Ideal: un teléfono viejo que quede fijo en casa.
- Conéctalo al **mismo WiFi** que la centralita.
- Ponlo a cargar permanentemente y desactiva el ahorro de batería para esa app.

## 2. Dale IP fija en el router (importante)

En la administración de tu router (normalmente `192.168.1.1`), busca **DHCP → reservas** y asigna una **IP fija** a ese Android, por ejemplo `192.168.1.50`.

## 3. Instala gsm2sip

1. Descarga el APK desde las **[releases del proyecto](https://github.com/pulpoff/gsm2sip/releases)** (permite "instalar apps de orígenes desconocidos" cuando te lo pida).
2. Abre la app y configura:

| Campo de la app | Valor |
|---|---|
| SIP Server / Servidor | IP de la centralita (ej. `192.168.1.10`) |
| Puerto | `5060` |
| Usuario SIP | `gsm` |
| Contraseña | la clave que imprimió `scripts/instalar.sh` |
| **Own Number** | tu número de SIM en formato internacional, ej. `+5215512345678` (con el `+` y código de país) |

3. Pulsa **Start**. El indicador de la app se pone **verde** cuando la pasarela queda registrada en la centralita.

## 4. Conecta la IP del Android a la centralita

Edita `asterisk/conf/pjsip.conf` y pon la IP fija del paso 2:

```
[gsm-ip]
type=identify
endpoint=gsm
match=192.168.1.50
```

Luego: `docker compose restart`

## 5. Pruébalo

- **Saliente:** desde cualquier extensión interna (ej. 100) marca un número real completo, ej. `5512345678`. La centralita lo envía al Android y este marca por GSM con tu SIM.
- **Entrante:** llama desde otro móvil a tu número de SIM. Deben sonar todas las extensiones internas (100 a 104).

## Problemas frecuentes

| Síntoma | Solución |
|---|---|
| La app no se registra (indicador rojo) | Revisa IP del servidor, usuario `gsm` y clave; comprueba que ambos estén en el mismo WiFi |
| Marco un número y escucho tono de ocupado | La app no está registrada, o la IP en `[gsm-ip]` no coincide con la del Android |
| Suena el Android pero no la centralita | Falta la IP fija / el `match` de `[gsm-ip]`, o no pusiste el **Own Number** con `+` |
| No hay audio en una dirección | Revisa que el Android tenga buena señal WiFi; evita ahorro de batería en la app |

## Alternativas de hardware (opcional)

Si prefieres no usar un Android, existen pasarelas GSM de hardware que hacen lo mismo:

- **GoIP / bancos de 4–8 SIM**: se conectan por cable de red y registran cada SIM como extensión SIP (configuración casi idéntica).
- **Módem USB Huawei (E1550/E3131) + módulo `chan_dongle`** de Asterisk en un Raspberry Pi: opción más técnica y económica, con una sola SIM.

## Aviso legal y de operador

Muchas operadoras móviles **prohíben pasarelas GSM** en sus contratos y pueden suspender la SIM ante uso masivo o comercial. Para uso doméstico y personal (familia, casa, pequeño negocio propio) el uso normal de tus propios minutos no suele dar problemas, pero haz un uso responsable y revisa las condiciones de tu operador.
