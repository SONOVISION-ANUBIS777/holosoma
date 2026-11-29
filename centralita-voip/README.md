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

## Seguridad

- Todo funciona **solo dentro de tu red local**. **No abras el puerto 5060 ni los puertos RTP en el router** hacia internet.
- Si quieres llamar desde fuera de casa, usa una **VPN** (WireGuard o Tailscale, gratis) para entrar a tu red primero.
- Las claves se generan aleatorias al instalar; cámbialas cuando quieras editando `asterisk/conf/pjsip.conf` y ejecutando `docker compose restart`.

## Coste real

- **Llamadas por WiFi entre tus dispositivos:** $0 para siempre.
- **Llamadas a números reales:** consumen los minutos/saldo de la SIM del Android (es tu propia línea celular; ninguna red móvil regala llamadas gratis a terceros, y evitar ese costo exigiría un proveedor externo).

## Aviso importante

Algunas operadoras móviles **prohíben el uso de pasarelas GSM** en sus términos de servicio y podrían bloquear la SIM si detectan uso masivo. Para uso personal/familiar normal no suele haber problema, pero úsalo con criterio.
