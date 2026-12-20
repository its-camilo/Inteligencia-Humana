#!/bin/sh
# Variables y funciones comunes de los scripts de deploy/. No se ejecuta solo: lo cargan los demás con ". ".
# IH_DIR es la carpeta del backend en el VPS (la que tiene docker-compose.prod.yml y .env.prod).
IH_DIR="${IH_DIR:-/opt/inteligencia-humana/backend}"
ENV_FILE="${ENV_FILE:-$IH_DIR/.env.prod}"
COMPOSE_PROJECT="${COMPOSE_PROJECT:-inteligencia-humana}"
# Archivos del compose relativos a IH_DIR, separados por espacios. Vacío = prod + override.yml si existe.
COMPOSE_FILES="${COMPOSE_FILES-}"

_compose_files() {
    if [ -n "$COMPOSE_FILES" ]; then
        printf '%s\n' "$COMPOSE_FILES"
        return
    fi
    printf 'docker-compose.prod.yml'
    if [ -f "$IH_DIR/docker-compose.override.yml" ]; then
        printf ' docker-compose.override.yml'
    fi
}
# Estado del monitoreo (transiciones fallo/recuperación); debe poder escribirlo el usuario ih.
ALERT_STATE_FILE="${ALERT_STATE_FILE:-/var/lib/inteligencia-humana/monitor-alert.state}"

compose() {
    # Ojo: no usar nombres genéricos (file, extras): en sh las variables son
    # globales y pisarían las del script que carga este archivo (backup.sh
    # perdía su $file y verificaba otro archivo, declarando ilegible un
    # respaldo válido).
    _compose_extras=""
    for _compose_file in $(_compose_files); do
        _compose_extras="$_compose_extras -f $IH_DIR/$_compose_file"
    done
    # shellcheck disable=SC2086
    docker compose -p "$COMPOSE_PROJECT" --env-file "$ENV_FILE" $_compose_extras "$@"
}

# Lee UNA variable del archivo de entorno sin ejecutarlo como shell (así un valor con espacios o $ no se interpreta).
env_value() {
    sed -n "s/^$1=//p" "$ENV_FILE" | tail -n 1
}

_state_read() {
    MONITOR_STATE_STATUS=""
    MONITOR_STATE_FINGERPRINT=""
    if [ -f "$ALERT_STATE_FILE" ]; then
        MONITOR_STATE_STATUS="$(sed -n 's/^status=//p' "$ALERT_STATE_FILE" | tail -n 1)"
        MONITOR_STATE_FINGERPRINT="$(sed -n 's/^fingerprint=//p' "$ALERT_STATE_FILE" | tail -n 1)"
    fi
}

_state_write() {
    status="$1"
    fingerprint="$2"
    dir="$(dirname "$ALERT_STATE_FILE")"
    mkdir -p "$dir" 2>/dev/null || true
    umask 077
    {
        printf 'status=%s\n' "$status"
        printf 'fingerprint=%s\n' "$fingerprint"
    } > "$ALERT_STATE_FILE.tmp" && mv "$ALERT_STATE_FILE.tmp" "$ALERT_STATE_FILE"
}

_fingerprint() {
    # cksum está en POSIX; identifica el mismo texto de fallo sin guardar el mensaje entero en disco.
    printf '%s' "$1" | cksum | awk '{print $1}'
}

# Envía el aviso por los canales configurados (webhook y/o correo). Los errores de envío no propagan.
_alert_deliver() {
    message="$1"
    url="$(env_value ALERT_WEBHOOK_URL)"
    if [ -n "$url" ]; then
        payload="$(printf '{"content":"Inteligencia Humana: %s","text":"Inteligencia Humana: %s"}' \
            "$(printf '%s' "$message" | sed 's/\\/\\\\/g; s/"/\\"/g')" \
            "$(printf '%s' "$message" | sed 's/\\/\\\\/g; s/"/\\"/g')")"
        curl -fsS -m 10 -H 'Content-Type: application/json' -d "$payload" "$url" >/dev/null 2>&1 || true
    fi
    if [ -n "$(env_value ALERT_EMAIL)" ]; then
        subject="Inteligencia Humana — alerta de monitoreo"
        printf '%s' "$message" | compose run --rm --no-deps -T api \
            python manage.py send_ops_alert --subject "$subject" >/dev/null 2>&1 || true
    fi
}

# Aviso de prueba: ignora el estado y usa ambos canales si están definidos.
alert_test() {
    host="$(hostname 2>/dev/null || echo vps)"
    now="$(date -u +%FT%TZ)"
    message="Prueba de monitoreo desde $host ($now). Si llegó, ALERT_EMAIL y Gmail responden bien."
    echo "PRUEBA: $message" >&2
    _alert_deliver "$message"
}

# Registra una falla y avisa solo en la transición a fallo o si cambió el conjunto de problemas.
alert_failure() {
    message="$1"
    fp="$(_fingerprint "$message")"
    _state_read
    if [ "$MONITOR_STATE_STATUS" = "failing" ] && [ "$MONITOR_STATE_FINGERPRINT" = "$fp" ]; then
        echo "ALERTA (sin reenvío): $message" >&2
        return 0
    fi
    echo "ALERTA: $message" >&2
    _alert_deliver "$message"
    _state_write failing "$fp"
}

# Si veníamos en fallo, avisa recuperación y limpia el estado.
alert_recovered() {
    _state_read
    if [ "$MONITOR_STATE_STATUS" = "failing" ]; then
        message="el monitoreo del VPS volvió a OK ($(date -u +%FT%TZ))."
        echo "RECUPERACIÓN: $message" >&2
        _alert_deliver "Recuperación: $message"
    fi
    _state_write ok ""
}

# Para backup.sh y otros avisos puntuales: sin deduplicación (el respaldo corre una vez al día).
alert() {
    message="$1"
    echo "ALERTA: $message" >&2
    _alert_deliver "$message"
}