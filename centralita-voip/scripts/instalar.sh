#!/usr/bin/env bash
# =====================================================================
# Instalador de la centralita VoIP propia
# Requisito: Linux (Debian/Ubuntu/Raspberry Pi OS) con sudo
# Uso:       sudo bash scripts/instalar.sh
# =====================================================================
set -euo pipefail
cd "$(dirname "$0")/.."

if [ "$(id -u)" -ne 0 ]; then
  echo "Ejecuta este script con sudo:  sudo bash scripts/instalar.sh"
  exit 1
fi

if ! command -v docker >/dev/null 2>&1; then
  echo "==> Docker no esta instalado. Instalandolo (tarda unos minutos)..."
  curl -fsSL https://get.docker.com | sh
  systemctl enable --now docker
fi

if ! docker compose version >/dev/null 2>&1; then
  echo "==> Tu Docker no incluye 'docker compose'. Actualiza Docker:"
  echo "    curl -fsSL https://get.docker.com | sh"
  exit 1
fi

echo "==> Generando claves seguras para las extensiones..."
CLAVE="$(openssl rand -hex 12)"
CLAVE_API="$(openssl rand -hex 16)"
sed -i "s/CAMBIA_ESTA_CLAVE/${CLAVE}/g" asterisk/conf/pjsip.conf
sed -i "s/CAMBIA_ESTA_CLAVE_AMI/${CLAVE}/g" asterisk/conf/manager.conf
printf 'ANUBIS_CLAVE=%s\nANUBIS_API_CLAVE=%s\n' "$CLAVE" "$CLAVE_API" > .env

echo "==> Construyendo y arrancando la centralita (la primera vez tarda)..."
docker compose up -d --build

IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
IP="${IP:-<IP-DEL-SERVIDOR>}"

echo
echo "============================================================"
echo "  CENTRALITA EN MARCHA"
echo "============================================================"
echo
echo "  Servidor (dominio SIP):  ${IP}:5060"
echo
echo "  Extensiones internas (sirven para apps de telefono):"
for EXT in 100 101 102 103 104; do
  echo "    - usuario: ${EXT}   clave: ${CLAVE}"
done
echo
echo "  Pasarela GSM (app gsm2sip en el Android con SIM):"
echo "    - usuario: gsm   clave: ${CLAVE}"
echo
echo "  Panel VoIPGuard (monitor de extorsion, mismo navegador de casa):"
echo "    - http://${IP}:8080"
echo
echo "  ANUBIS, asistente de voz (habla, monitorea y obedece):"
echo "    - http://${IP}:8081"
echo
echo "  Conector para otras IA (MCP + OpenAPI):"
echo "    - MCP:   http://${IP}:8081/mcp"
echo "    - OpenAPI: http://${IP}:8081/conector/openapi.json"
echo "    - Clave API (cabecera X-API-Key): ${CLAVE_API}"
echo "    - Guia: docs/conector-ia.md"
echo
echo "  Siguientes pasos:"
echo "    1. Configura tus telefonos:  docs/apps-telefonos.md"
echo "    2. Configura la pasarela SIM: docs/pasarela-gsm.md"
echo "    3. En docs/pasarela-gsm.md te dicen como poner la IP"
echo "       fija del Android en asterisk/conf/pjsip.conf"
echo "============================================================"
