#!/bin/sh
# Prepara la base de datos y lanza el comando del contenedor (gunicorn por defecto).
# Solo el servicio "api" corre esto; los comandos de mantenimiento usan `exec`, no pasan por aquí.
set -eu

python manage.py migrate --noinput
python manage.py loaddata catalog
python manage.py shell -c "from config.cache import invalidate_catalog; invalidate_catalog()"
# Administrador local: solo si LOCAL_ADMIN_PASSWORD está definida. Un fallo aquí no debe impedir arrancar.
python manage.py create_local_admin --from-env || echo "create_local_admin: omitido (revisa LOCAL_ADMIN_PASSWORD)" >&2

exec "$@"
