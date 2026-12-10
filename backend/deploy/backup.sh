#!/bin/sh
# Respaldo de la base de datos con pg_dump (formato custom, comprimido). Lo ejecuta ih-backup.timer cada día.
#   ./backup.sh            hace un respaldo y borra los que pasen de BACKUP_KEEP_DAYS días
# Restaurar: ver docs/DESPLIEGUE-VPS.md (sección Respaldos).
set -eu
. "$(dirname "$0")/common.sh"

BACKUP_DIR="$(env_value BACKUP_DIR)"; BACKUP_DIR="${BACKUP_DIR:-/var/backups/inteligencia-humana}"
KEEP_DAYS="$(env_value BACKUP_KEEP_DAYS)"; KEEP_DAYS="${KEEP_DAYS:-14}"

umask 077                      # el respaldo contiene datos personales: solo lo lee quien lo creó
mkdir -p "$BACKUP_DIR"
stamp="$(date -u +%Y%m%dT%H%M%SZ)"
file="$BACKUP_DIR/ih-$stamp.dump"

# pg_dump corre DENTRO del contenedor de la base, con el usuario y la base que el propio contenedor ya conoce:
# la contraseña no pasa por este script ni por la línea de comandos.
if ! compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom --compress=6' > "$file.partial"; then
    rm -f "$file.partial"
    alert "falló el respaldo de la base de datos"
    exit 1
fi
# Un respaldo vacío o que pg_restore no sabe leer no sirve: se verifica antes de darlo por bueno.
if [ ! -s "$file.partial" ] || ! compose exec -T db pg_restore --list < "$file.partial" >/dev/null; then
    rm -f "$file.partial"
    alert "el respaldo salió vacío o ilegible"
    exit 1
fi
mv "$file.partial" "$file"
echo "Respaldo creado: $file ($(du -h "$file" | cut -f1))"

# Rotación: borra solo respaldos propios (ih-*.dump) más viejos que KEEP_DAYS.
find "$BACKUP_DIR" -maxdepth 1 -name 'ih-*.dump' -type f -mtime "+$KEEP_DAYS" -print -delete
