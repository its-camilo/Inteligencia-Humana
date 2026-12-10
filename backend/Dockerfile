# Imagen del backend para un VPS arm64 (por ejemplo Oracle Ampere o AWS Graviton).
#   docker build -t inteligencia-humana-api .            (en el propio VPS arm64)
#   docker buildx build --platform linux/arm64 -t ... .  (desde una máquina x86 con buildx y QEMU)
FROM --platform=linux/arm64 python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# psycopg[binary] y PyMySQL traen ruedas (wheels) para arm64: no hace falta compilador ni libpq-dev.
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .

# Archivos estáticos (admin de Django) para WhiteNoise. Los valores son solo para que collectstatic arranque;
# no se guardan en la imagen y no son secretos.
# La carpeta de evidencias de pagos es el destino del volumen de docker-compose.prod.yml: Docker copia de aquí
# el dueño (app) al crear el volumen vacío. Si no, el usuario app no podría escribir.
RUN DEBUG=false SECRET_KEY=build-only DB_ENGINE=sqlite python manage.py collectstatic --noinput \
    && useradd --system --uid 10001 --no-create-home app \
    && mkdir -p /var/lib/inteligencia-humana/payouts \
    && chown -R app:app /app /var/lib/inteligencia-humana
USER app

EXPOSE 8000

# Un solo worker con hilos: la caché (LocMem) vive en la memoria de cada proceso, y con varios workers
# la invalidación de las listas públicas fallaría (ver config/cache.py).
COPY --chmod=0755 deploy/entrypoint.sh /usr/local/bin/entrypoint.sh
ENTRYPOINT ["entrypoint.sh"]
CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "1", "--worker-class", "gthread", "--threads", "4", "--timeout", "60", "--access-logfile", "-"]
