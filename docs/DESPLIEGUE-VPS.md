# Despliegue en un VPS (arm64)

Backend Django + PostgreSQL + HTTPS automático con Docker Compose en un VPS arm64. El frontend va aparte, en Vercel.
Render sigue funcionando como hasta ahora (`render.yaml`); esta guía es la alternativa con servidor propio.

```
internet ──443──> Caddy (HTTPS, subdominio de la API) ──> api (gunicorn) ──> db (PostgreSQL) y redis (caché, sin puertos públicos)
Vercel (frontend, vercel.json) ──────────── llama a https://api.tudominio.com/api
```

## Qué hay en el repositorio

| Archivo | Para qué |
|---|---|
| `backend/Dockerfile` | Imagen arm64 del backend (Python 3.12, usuario sin privilegios). |
| `backend/docker-compose.prod.yml` | `db` (Postgres 16), `redis` (7), `api` y `caddy`. La base y Redis no publican puertos. |
| `backend/deploy/Caddyfile` | HTTPS por subdominio. El dominio sale de `API_DOMAIN`. |
| `backend/.env.prod.example` | Plantilla de variables. Se copia a `.env.prod` (ignorado por git). |
| `backend/deploy/entrypoint.sh` | Al arrancar: `migrate`, `loaddata catalog`, invalidar caché del catálogo, `create_local_admin --from-env`. |
| `backend/deploy/backup.sh` | Respaldo con `pg_dump` y rotación. |
| `backend/deploy/monitor.sh` | Monitoreo básico. |
| `backend/deploy/upgrade-api.sh` | Actualiza `api` pausando `ih-monitor.timer` (evita alertas falsas). |
| `backend/deploy/systemd/*.service`, `*.timer` | Timers de `send_due_notifications`, `send_payout_emails`, `sync_pending_payments`, `close_sessions`, respaldo y monitoreo. |
| `frontend/vercel.json` | Reescritura SPA (las rutas de React Router no dan 404) y caché de `/assets/`. |

No hay secretos en el repositorio: todo sale de `.env.prod`, que solo existe en el servidor.

En el VPS se usa el **nombre de proyecto** del compose (`inteligencia-humana`, ver `name:` en `docker-compose.prod.yml`) y, si existe,
un `docker-compose.override.yml` local (no va en el repo). Desde `backend/`:

```bash
COMPOSE="docker compose -p inteligencia-humana -f docker-compose.prod.yml -f docker-compose.override.yml --env-file .env.prod"
```

Si aún no tienes override, créalo vacío o quita `-f docker-compose.override.yml` hasta que lo necesites.

## 1. Antes de empezar

- Un VPS arm64 con Ubuntu 22.04 o 24.04, con los puertos 80 y 443 abiertos (incluido UDP 443 para HTTP/3).
- Docker con el plugin Compose: `curl -fsSL https://get.docker.com | sh`.
- Un subdominio para la API (por ejemplo `api.tudominio.com`) con un registro DNS **A** (y **AAAA** si usas IPv6) hacia la IP del VPS.
  Caddy no puede obtener el certificado si el DNS aún no apunta al servidor.

## 2. Instalar

```bash
mkdir -p /opt/inteligencia-humana /var/backups/inteligencia-humana /var/lib/inteligencia-humana
git clone <URL-DEL-REPOSITORIO> /opt/inteligencia-humana
cd /opt/inteligencia-humana/backend
cp .env.prod.example .env.prod && chmod 600 .env.prod
```

Las unidades systemd del repo no fijan `User=` (corren como **root**, como en el VPS habitual). Si prefieres un usuario dedicado, créalo en el grupo `docker`, ajusta permisos de las rutas y añade `User=` / `Group=docker` en los `.service`.

Edita `.env.prod`. Lo mínimo para arrancar:

| Variable | Valor |
|---|---|
| `API_DOMAIN` | `api.tudominio.com` |
| `ACME_EMAIL` | tu correo (avisos de Let's Encrypt) |
| `POSTGRES_PASSWORD` | una clave larga y propia |
| `REDIS_PASSWORD` | `python3 -c "import secrets; print(secrets.token_urlsafe(32))"` (caché compartida y límites DRF) |
| `SECRET_KEY` | `python3 -c "import secrets; print(secrets.token_urlsafe(50))"` |
| `CORS_ALLOWED_ORIGINS` | la URL del frontend en Vercel, sin barra final |
| `GOOGLE_CLIENT_ID` | el ID de cliente OAuth de Google (el mismo del frontend) |
| `LOCAL_ADMIN_PASSWORD` | contraseña del administrador local (12 o más caracteres) |

Wompi, Gmail y la IA son opcionales: sin sus variables esas funciones quedan apagadas (ver `backend/.env.example`).

Levanta todo:

```bash
COMPOSE="docker compose -p inteligencia-humana -f docker-compose.prod.yml -f docker-compose.override.yml --env-file .env.prod"
$COMPOSE up -d --build
$COMPOSE ps     # los cuatro servicios en "running"
curl -i https://api.tudominio.com/api/categories/                      # 200
```

La primera vez, Caddy tarda unos segundos en emitir el certificado. Si falla, mira `$COMPOSE logs caddy`
(casi siempre es el DNS o un puerto cerrado).

### Conexión a la base de datos (SSL)

`DATABASE_URL` se arma sola en el compose y apunta al Postgres interno (`db`). Ese Postgres no habla SSL y la conexión no sale del host,
así que el compose define `DATABASE_SSL_REQUIRE=false`. El backend exige SSL por defecto (Neon). Para usar un Postgres externo,
define `DATABASE_URL` en `.env.prod`, quita `DATABASE_SSL_REQUIRE` del compose, o escribe `?sslmode=require` en la propia URL (lo que diga la URL manda).

## 3. Frontend en Vercel

1. Importa el repositorio en Vercel y elige `frontend` como *Root Directory*. `vercel.json` ya define el build y la reescritura SPA.
2. Variables de entorno del proyecto: `VITE_API_URL=https://api.tudominio.com/api` y `VITE_GOOGLE_CLIENT_ID=<ID de cliente de Google>`.
3. En Google Cloud, agrega la URL de Vercel a los orígenes autorizados del cliente OAuth.
4. Pon esa misma URL en `CORS_ALLOWED_ORIGINS` (y `APP_URL`, para los enlaces de los correos) y reinicia la API:
   `docker compose -p inteligencia-humana -f docker-compose.prod.yml -f docker-compose.override.yml --env-file .env.prod up -d`.

Vite 8 necesita Node 20.19 o superior (o 22.12+). Vercel usa una versión compatible por defecto.

## 4. Tareas programadas (systemd)

Los timers ejecutan los comandos dentro del contenedor `api`:

| Timer | Qué hace | Frecuencia |
|---|---|---|
| `ih-send-notifications` | `send_due_notifications`: correos por Gmail y recordatorios dentro de la app | cada 5 min |
| `ih-send-payout-emails` | `send_payout_emails`: correos de pagos a tutores y pasa a revisión las solicitudes que ya tienen todas las opiniones | cada 5 min |
| `ih-sync-payments` | `sync_pending_payments`: confirma con Wompi los pagos pendientes | cada 5 min |
| `ih-close-sessions` | `close_sessions`: pasa a "realizada" las tutorías que terminaron | cada 15 min |
| `ih-backup` | `deploy/backup.sh` | todos los días 03:30 |
| `ih-monitor` | `deploy/monitor.sh` | cada 5 min |

```bash
sudo cp /opt/inteligencia-humana/backend/deploy/systemd/ih-*.service /opt/inteligencia-humana/backend/deploy/systemd/ih-*.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now ih-send-notifications.timer ih-send-payout-emails.timer ih-sync-payments.timer ih-close-sessions.timer ih-backup.timer ih-monitor.timer
systemctl list-timers 'ih-*'
journalctl -u ih-send-notifications.service -n 20      # salida de la última corrida
```

Las unidades corren como root, suponen la ruta `/opt/inteligencia-humana/backend` (`IH_DIR`) y los scripts en `/usr/local/lib/ih/` (ver sección 6). Si usas otras rutas, cámbialas en los `.service` y en la copia de `deploy/*.sh`.
Sin credenciales de Gmail o de Wompi, esos comandos terminan bien y no hacen nada.

## 5. Respaldos

`backup.sh` hace `pg_dump` en formato custom desde dentro del contenedor de la base (la contraseña no pasa por el script),
comprueba que el archivo se pueda leer con `pg_restore --list` y borra los de más de `BACKUP_KEEP_DAYS` días (14 por defecto).
Los archivos quedan en `BACKUP_DIR` (`/var/backups/inteligencia-humana`) con permiso 600, porque tienen datos personales.

```bash
/usr/local/lib/ih/backup.sh     # respaldo manual (si ya copiaste deploy/ a /usr/local/lib/ih/)
```

Restaurar (en una base vacía o aceptando que se reemplaza):

```bash
cd /opt/inteligencia-humana/backend
C="docker compose -p inteligencia-humana -f docker-compose.prod.yml -f docker-compose.override.yml --env-file .env.prod"
$C stop api
$C exec -T db sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists --no-owner' < /var/backups/inteligencia-humana/ih-AAAAMMDDTHHMMSSZ.dump
$C start api
```

Un respaldo en el mismo disco no protege de perder el servidor. Copia la carpeta a otro lugar (otro servidor o un bucket) con `rclone` o `rsync`.
Prueba una restauración completa antes de necesitarla.

**Las evidencias de pagos no están en `pg_dump`.** Las fotos y PDF que suben los tutores viven en el volumen `payout_evidence`
(montado en `/var/lib/inteligencia-humana/payouts` dentro de `api`). `backup.sh` no lo incluye: respáldalo aparte, con la misma
frecuencia que la base de datos. Sin ese volumen, las solicitudes de pago quedan sin sus soportes.

```bash
# Respaldo del volumen (detén api un momento para una copia consistente, o acepta una copia en caliente)
docker run --rm -v inteligencia-humana_payout_evidence:/src:ro -v /var/backups/inteligencia-humana:/dst alpine \
  tar -czf /dst/payouts-$(date -u +%Y%m%dT%H%M%SZ).tar.gz -C /src .
```

El nombre del volumen depende del nombre del proyecto (`name:` en el compose); revísalo con `docker volume ls`.

## 6. Monitoreo

`monitor.sh` revisa: los cuatro contenedores sanos, que `https://API_DOMAIN/api/categories/` responda 200, disco por debajo de 85 %,
certificado con más de 14 días de vigencia y un respaldo de las últimas 36 horas. Si algo falla, sale con código 1 (el timer queda en
*failed*: `systemctl --failed`) y escribe en el journal.

### Alertas por correo y webhook

| Variable | Uso |
|---|---|
| `ALERT_EMAIL` | Lista de correos separados por comas. El monitor ejecuta `manage.py send_ops_alert` dentro de un contenedor efímero (`compose run --rm --no-deps api`), así el aviso sale aunque el servicio `api` esté caído. Usa las mismas credenciales `GMAIL_*` que los recordatorios de tutorías. |
| `ALERT_WEBHOOK_URL` | Opcional. POST JSON a Discord o Slack (igual que antes). |

Si defines ambas, se usan las dos. Para no inundar la bandeja, el monitor guarda estado en `ALERT_STATE_FILE` (por defecto `/var/lib/inteligencia-humana/monitor-alert.state`): envía un correo al **empezar** un fallo (o si cambia el texto del fallo) y otro cuando **todo vuelve a OK**. Un fallo al enviar no tumba el script de monitoreo.

Los scripts del host (`monitor.sh`, `backup.sh`, `common.sh`) conviene instalarlos fuera del clon de git, para que un `git pull` no los pise antes de que los revises:

```bash
sudo mkdir -p /usr/local/lib/ih
cp /opt/inteligencia-humana/backend/deploy/common.sh \
   /opt/inteligencia-humana/backend/deploy/monitor.sh \
   /opt/inteligencia-humana/backend/deploy/backup.sh \
   /opt/inteligencia-humana/backend/deploy/upgrade-api.sh \
   /usr/local/lib/ih/
chmod 755 /usr/local/lib/ih/*.sh
mkdir -p /var/lib/inteligencia-humana
```

`common.sh` usa por defecto `-p inteligencia-humana`, `--env-file .env.prod`, `docker-compose.prod.yml` y `docker-compose.override.yml` **solo si ese archivo existe** en `IH_DIR`. Las unidades `ih-monitor` e `ih-backup` pueden fijar `COMPOSE_FILES` explícitamente. Tras copiar scripts o unidades:

```bash
sudo cp /opt/inteligencia-humana/backend/deploy/systemd/ih-monitor.service \
       /opt/inteligencia-humana/backend/deploy/systemd/ih-backup.service \
       /etc/systemd/system/
sudo systemctl daemon-reload
```

Agrega en `.env.prod` (y despliega la API para que el contenedor vea la variable):

```bash
ALERT_EMAIL=admin@unal.edu.co,otro@unal.edu.co
```

Prueba manual:

```bash
export IH_DIR=/opt/inteligencia-humana/backend
export COMPOSE_PROJECT=inteligencia-humana
export COMPOSE_FILES="docker-compose.prod.yml docker-compose.override.yml"
/usr/local/lib/ih/monitor.sh --test-alert
```

Deberías recibir el correo de prueba y ver salida en `journalctl -u ih-monitor.service`.

Para un monitoreo desde afuera del servidor, apunta un servicio como UptimeRobot a `https://API_DOMAIN/api/categories/`.

## 7. Actualizar

Durante un `up --build` de la API, `ih-monitor` puede ver `api` caído o *unhealthy* y mandar un correo de falsa alarma. Pausa el timer antes del despliegue y vuelve a activarlo al terminar.

**Recomendado** (usa `upgrade-api.sh`, que hace `stop` del timer/servicio, `compose up -d --build api` y `start` del timer con `trap` por si falla el build):

```bash
cd /opt/inteligencia-humana && git pull
cp backend/deploy/upgrade-api.sh /usr/local/lib/ih/   # si cambió el script
/usr/local/lib/ih/upgrade-api.sh
```

**Manual** (equivalente):

```bash
systemctl stop ih-monitor.timer ih-monitor.service
cd /opt/inteligencia-humana/backend
docker compose -p inteligencia-humana -f docker-compose.prod.yml -f docker-compose.override.yml --env-file .env.prod up -d --build api
systemctl start ih-monitor.timer
```

Las migraciones corren solas al arrancar el contenedor. Haz un respaldo antes de actualizar si el cambio trae migraciones.

## Notas

- La API corre con **un solo worker** de gunicorn con hilos. La caché usa **Redis** (`REDIS_URL` en el compose); así los límites de DRF y las
  listas públicas se comparten si más adelante subes workers. El volumen `redisdata` guarda la persistencia AOF de Redis (no sustituye respaldos de Postgres).
- El `docker-compose.override.yml` es local del servidor (puertos, ajustes); no lo subas al repo. Los comandos de esta guía ya lo incluyen.
- No hace falta poner `DJANGO_SETTINGS_MODULE` en `.env.prod`: `manage.py` y la imagen Docker ya cargan `config.settings`.
- `ALLOWED_HOSTS` incluye `api`, `127.0.0.1` y `localhost` además del dominio, porque los health checks de Docker y de Caddy llaman por esos nombres.
- Para construir la imagen desde una máquina x86: `docker buildx build --platform linux/arm64 -t inteligencia-humana-api backend`.
