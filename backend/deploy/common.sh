#!/bin/sh
# Variables y funciones comunes de los scripts de deploy/. No se ejecuta solo: lo cargan los demás con ". ".
# IH_DIR es la carpeta del backend en el VPS (la que tiene docker-compose.prod.yml y .env.prod).
IH_DIR="${IH_DIR:-/opt/inteligencia-humana/backend}"
ENV_FILE="${ENV_FILE:-$IH_DIR/.env.prod}"

compose() {
    docker compose -f "$IH_DIR/docker-compose.prod.yml" --env-file "$ENV_FILE" "$@"
}

# Lee UNA variable del archivo de entorno sin ejecutarlo como shell (así un valor con espacios o $ no se interpreta).
env_value() {
    sed -n "s/^$1=//p" "$ENV_FILE" | tail -n 1
}

# Envía un aviso a ALERT_WEBHOOK_URL si existe; si no, solo queda en el registro (journalctl).
alert() {
    echo "ALERTA: $1" >&2
    url="$(env_value ALERT_WEBHOOK_URL)"
    if [ -n "$url" ]; then
        # Cuerpo compatible con Discord ("content") y Slack ("text"). Un fallo al avisar no tapa el aviso original.
        curl -fsS -m 10 -H 'Content-Type: application/json' \
            -d "{\"content\":\"Inteligencia Humana: $1\",\"text\":\"Inteligencia Humana: $1\"}" "$url" >/dev/null 2>&1 || true
    fi
}
