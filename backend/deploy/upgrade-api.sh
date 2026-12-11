#!/bin/sh
# Actualiza el servicio api (build + up) pausando el timer de monitoreo para evitar alertas falsas.
# Instálalo junto a monitor.sh en /usr/local/lib/ih/ (ver docs/DESPLIEGUE-VPS.md).
set -eu
. "$(dirname "$0")/common.sh"

MONITOR_TIMER=ih-monitor.timer
MONITOR_SERVICE=ih-monitor.service

_resume_monitor() {
    if command -v systemctl >/dev/null 2>&1; then
        systemctl start "$MONITOR_TIMER" 2>/dev/null || true
    fi
}

if command -v systemctl >/dev/null 2>&1; then
    systemctl stop "$MONITOR_TIMER" 2>/dev/null || true
    systemctl stop "$MONITOR_SERVICE" 2>/dev/null || true
    trap _resume_monitor EXIT
fi

# Solo reconstruye api (no caddy ni mcp); db/redis se levantan si hiciera falta por dependencias.
compose up -d --build api
