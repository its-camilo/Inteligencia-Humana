#!/bin/sh
# Monitoreo básico: contenedores, API por HTTPS, espacio en disco, vigencia del certificado y edad del último respaldo.
# Lo ejecuta ih-monitor.timer cada 5 minutos. Sale con código 1 si algo falla (journalctl + alertas por correo/webhook).
set -u
. "$(dirname "$0")/common.sh"

if [ "${1:-}" = "--test-alert" ]; then
    alert_test
    exit 0
fi

problems=""
fail() { problems="$problems; $1"; }

# 1. Los servicios deben estar corriendo (y sanos, si tienen health check).
for service in db redis api mcp caddy; do
    state="$(compose ps --format '{{.State}} {{.Health}}' "$service" 2>/dev/null | head -n 1)"
    case "$state" in
        "running healthy"|"running ") ;;
        *) fail "$service no está sano ($state)" ;;
    esac
done

# 2. La API responde a través de Caddy, con HTTPS válido.
domain="$(env_value API_DOMAIN)"
if [ -n "$domain" ]; then
    code="$(curl -s -o /dev/null -m 10 -w '%{http_code}' "https://$domain/api/categories/" || true)"
    [ "$code" = "200" ] || fail "https://$domain/api/categories/ respondió '$code'"
fi

# 3. Disco: avisa por encima de 85 % en la partición de Docker.
used="$(df -P /var/lib/docker 2>/dev/null | awk 'NR==2 {gsub("%","",$5); print $5}')"
[ -z "$used" ] || [ "$used" -lt 85 ] || fail "disco al ${used}%"

# 4. Certificado: avisa si vence en menos de 14 días (Caddy lo renueva solo; esto detecta que no lo logró).
if [ -n "$domain" ] && command -v openssl >/dev/null 2>&1; then
    if ! echo | openssl s_client -servername "$domain" -connect "$domain:443" 2>/dev/null \
            | openssl x509 -noout -checkend $((14 * 86400)) >/dev/null 2>&1; then
        fail "el certificado de $domain vence en menos de 14 días o no se pudo leer"
    fi
fi

# 5. El último respaldo no debe tener más de 36 horas.
backup_dir="$(env_value BACKUP_DIR)"; backup_dir="${backup_dir:-/var/backups/inteligencia-humana}"
if [ -z "$(find "$backup_dir" -maxdepth 1 -name 'ih-*.dump' -mmin -2160 2>/dev/null | head -n 1)" ]; then
    fail "no hay respaldos de las últimas 36 horas en $backup_dir"
fi

if [ -n "$problems" ]; then
    alert_failure "${problems#; }"
    exit 1
fi
alert_recovered
echo "OK $(date -u +%FT%TZ)"