from datetime import timedelta
from pathlib import Path
import os

from dotenv import load_dotenv
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / '.env')


def env_bool(name: str, default: bool = False) -> bool:
    return os.getenv(name, str(default)).lower() in ('1', 'true', 'yes')


DEBUG = env_bool('DEBUG', True)
# Sin SECRET_KEY en producción se detiene el arranque. El valor de desarrollo es público (está en el repo),
# y con él cualquiera firma tokens JWT válidos.
SECRET_KEY = os.getenv('SECRET_KEY', '') or ('solo-para-desarrollo-local-no-usar-en-produccion' if DEBUG else '')
if not SECRET_KEY:
    raise ImproperlyConfigured('Define SECRET_KEY en el entorno cuando DEBUG está desactivado.')
ALLOWED_HOSTS = os.getenv('ALLOWED_HOSTS', 'localhost,127.0.0.1').split(',')
CSRF_TRUSTED_ORIGINS = [o.strip() for o in os.getenv('CSRF_TRUSTED_ORIGINS', '').split(',') if o.strip()]

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'rest_framework',
    'corsheaders',
    'accounts',
    'catalog',
    'tutoring',
    'payments',
    'notifications',
    'reviews',
    'ai',
    'mcp_oauth',
]

MIDDLEWARE = [
    'corsheaders.middleware.CorsMiddleware',
    'django.middleware.security.SecurityMiddleware',
    'mcp_oauth.middleware.GisPopupCoopMiddleware',
    # Comprime las respuestas JSON y los estáticos. Va antes que los demás que tocan el cuerpo.
    'django.middleware.gzip.GZipMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    # ETag en cada GET y 304 si el cliente ya tiene la misma respuesta. Ahorra ancho de banda, no consultas.
    'django.middleware.http.ConditionalGetMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'
WSGI_APPLICATION = 'config.wsgi.application'

TEMPLATES = [{
    'BACKEND': 'django.template.backends.django.DjangoTemplates',
    'DIRS': [],
    'APP_DIRS': True,
    'OPTIONS': {'context_processors': [
        'django.template.context_processors.request',
        'django.contrib.auth.context_processors.auth',
        'django.contrib.messages.context_processors.messages',
    ]},
}]


def database_ssl_required(url: str) -> bool:
    """¿Se exige SSL a PostgreSQL? Por defecto sí (Neon). Se apaga de dos formas:

    - con `?sslmode=...` en la propia DATABASE_URL (gana lo que diga la URL), o
    - con DATABASE_SSL_REQUIRE=false, para un Postgres interno de Docker, que no habla SSL.
    """
    if 'sslmode=' in url:
        return False  # dj-database-url ya lleva el modo a las opciones y ssl_require lo pisaría
    return env_bool('DATABASE_SSL_REQUIRE', True)


if os.getenv('DATABASE_URL'):
    import dj_database_url
    db = dj_database_url.parse(
        os.environ['DATABASE_URL'],
        # conn_max_age=0 a propósito. Neon usa PgBouncer en modo transacción (el host con "-pooler"):
        # ahí una conexión persistente de Django puede quedar apuntando a una conexión del servidor
        # que el pooler ya reasignó o cerró. Con 0 se abre y se cierra por petición, y los health checks
        # descartan lo que esté muerto. Subirlo solo si se usa conexión directa (sin pooler) y se mide.
        conn_max_age=0,
        conn_health_checks=True,
        ssl_require=database_ssl_required(os.environ['DATABASE_URL']),
    )
    # Neon puede tardar en despertar el cómputo tras la inactividad del plan gratuito: un margen amplio
    # evita errores falsos en el primer acceso. Solo afecta a PostgreSQL por DATABASE_URL.
    db['OPTIONS'] = {**db.get('OPTIONS', {}), 'connect_timeout': 15}
    DATABASES = {'default': db}
elif os.getenv('DB_ENGINE', 'mysql') == 'sqlite':
    # SQLITE_PATH lo usa el E2E (frontend/e2e) para no tocar la base local de desarrollo.
    DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3',
                             'NAME': os.getenv('SQLITE_PATH') or BASE_DIR / 'db.sqlite3'}}
else:
    import pymysql  # Driver en Python puro: no hay que compilar nada en Windows ni macOS.
    pymysql.install_as_MySQLdb()
    DATABASES = {'default': {
        'ENGINE': 'django.db.backends.mysql',
        'NAME': os.getenv('DB_NAME', 'inteligencia_humana'),
        'USER': os.getenv('DB_USER', 'ih'),
        'PASSWORD': os.getenv('DB_PASSWORD', ''),
        'HOST': os.getenv('DB_HOST', '127.0.0.1'),
        'PORT': os.getenv('DB_PORT', '3306'),
        'OPTIONS': {'charset': 'utf8mb4'},
    }}

# Caché: Redis si hay REDIS_URL; si no, LocMem (dev/CI). Ver config/cache.py.
_REDIS_URL = os.getenv('REDIS_URL', '').strip()
if _REDIS_URL:
    CACHES = {
        'default': {
            'BACKEND': 'django_redis.cache.RedisCache',
            'LOCATION': _REDIS_URL,
            'OPTIONS': {'CLIENT_CLASS': 'django_redis.client.DefaultClient'},
        },
    }
else:
    CACHES = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': 'inteligencia-humana'}}

AUTH_USER_MODEL = 'accounts.Account'
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

LANGUAGE_CODE = 'es-co'
TIME_ZONE = 'America/Bogota'
USE_I18N = True
USE_TZ = True
STATIC_URL = 'static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'

REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': ['rest_framework_simplejwt.authentication.JWTAuthentication'],
    'DEFAULT_PERMISSION_CLASSES': ['rest_framework.permissions.IsAuthenticatedOrReadOnly'],
    'EXCEPTION_HANDLER': 'config.errors.exception_handler',
    # Límites por IP. Usan el backend de caché por defecto (Redis o LocMem).
    'DEFAULT_THROTTLE_RATES': {
        'admin_login': os.getenv('ADMIN_LOGIN_RATE', '10/min'),
        'wompi_webhook': '120/min',
        'wompi_payouts_webhook': '120/min',
        'payments_confirm': '30/min',
    },
}

SIMPLE_JWT = {
    'ACCESS_TOKEN_LIFETIME': timedelta(minutes=30),
    'REFRESH_TOKEN_LIFETIME': timedelta(days=7),
}

CORS_ALLOWED_ORIGINS = [o for o in os.getenv('CORS_ALLOWED_ORIGINS', 'http://localhost:5173').split(',') if o]

ALLOW_EMAIL_LOGIN = env_bool('ALLOW_EMAIL_LOGIN', DEBUG)
GOOGLE_CLIENT_IDS = [c.strip() for c in os.getenv('GOOGLE_CLIENT_ID', '').split(',') if c.strip()]
INSTITUTIONAL_DOMAIN = 'unal.edu.co'

if not DEBUG:
    # Render termina TLS en su proxy y reenvía el esquema original en este header.
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True

# Wompi (pagos). Las llaves solo vienen del entorno; sin ellas los pagos quedan apagados (503 PAYMENTS_DISABLED).
# WOMPI_ENV=sandbox usa las llaves de pruebas (pub_test_..., prv_test_...); production, las reales.
WOMPI_ENV = os.getenv('WOMPI_ENV', 'sandbox')
WOMPI_PUBLIC_KEY = os.getenv('WOMPI_PUBLIC_KEY', '')
WOMPI_PRIVATE_KEY = os.getenv('WOMPI_PRIVATE_KEY', '')
WOMPI_EVENTS_SECRET = os.getenv('WOMPI_EVENTS_SECRET', '')
WOMPI_INTEGRITY_SECRET = os.getenv('WOMPI_INTEGRITY_SECRET', '')
# Página del front a la que Wompi devuelve a la persona después de pagar (opcional).
WOMPI_REDIRECT_URL = os.getenv('WOMPI_REDIRECT_URL', '')
# Pagos a Terceros de Wompi (dispersiones al tutor). Credenciales propias, distintas de las de recaudo.
# Sin API key o sin user principal, el desembolso queda manual (como antes). La cuenta de origen sale de
# WOMPI_PAYOUTS_ACCOUNT_ID o, si falta, de GET /accounts (la Wompi Cuenta). BASE_URL es opcional: por
# defecto usa el host de producción o sandbox según WOMPI_ENV.
WOMPI_PAYOUTS_API_KEY = os.getenv('WOMPI_PAYOUTS_API_KEY', '')
WOMPI_PAYOUTS_USER_PRINCIPAL_ID = os.getenv('WOMPI_PAYOUTS_USER_PRINCIPAL_ID', '')
WOMPI_PAYOUTS_ACCOUNT_ID = os.getenv('WOMPI_PAYOUTS_ACCOUNT_ID', '')
WOMPI_PAYOUTS_BASE_URL = os.getenv('WOMPI_PAYOUTS_BASE_URL', '')
# Secreto de eventos de Pagos a Terceros (Desarrolladores > Pagos a Terceros > Secretos de integración).
# Es distinto de WOMPI_EVENTS_SECRET (recaudo). Sin él, el webhook de dispersiones responde 503.
WOMPI_PAYOUTS_EVENTS_SECRET = os.getenv('WOMPI_PAYOUTS_EVENTS_SECRET', '')
# Fotos y documentos de evidencia de las solicitudes de pago al tutor. Son datos personales: van fuera de
# MEDIA_ROOT y nunca se sirven por URL pública. Solo el administrador los descarga desde el admin.
PAYOUT_EVIDENCE_ROOT = os.getenv('PAYOUT_EVIDENCE_ROOT', str(BASE_DIR / 'private_media' / 'payouts'))

# Asistente de IA. Con AI_API_KEY vacío funciona solo con reglas. Compatible con la API de chat de OpenAI:
# cambia AI_BASE_URL y AI_MODEL para usar otro proveedor.
AI_API_KEY = os.getenv('AI_API_KEY', '')
AI_BASE_URL = os.getenv('AI_BASE_URL', 'https://api.openai.com/v1')
AI_MODEL = os.getenv('AI_MODEL', 'gpt-4o-mini')
AI_TIMEOUT_SECONDS = int(os.getenv('AI_TIMEOUT_SECONDS', '8'))
# Consultas al modelo externo por persona y día. Pasado el límite, responde con reglas (cuida el costo).
AI_DAILY_LIMIT = int(os.getenv('AI_DAILY_LIMIT', '30'))
# RAG del asistente con OpenRouter (modelos gratis). La llave solo por entorno; sin ella, reglas.
OPENROUTER_API_KEY = os.getenv('OPENROUTER_API_KEY', '')
OPENROUTER_BASE_URL = os.getenv('OPENROUTER_BASE_URL', 'https://openrouter.ai/api/v1')
OPENROUTER_MODEL = os.getenv('OPENROUTER_MODEL', 'openrouter/free')
OPENROUTER_TIMEOUT_SECONDS = int(os.getenv('OPENROUTER_TIMEOUT_SECONDS', '20'))
OPENROUTER_MAX_TOKENS = int(os.getenv("OPENROUTER_MAX_TOKENS", "600"))

# Correos de recordatorio por Gmail API (app notifications). Sin estas cuatro variables los correos quedan
# en cola y no se envía nada. El refresh token es un secreto: solo por entorno, nunca en el repo ni en logs.
# Ver docs/NOTIFICACIONES.md para sacarlo.
GMAIL_SENDER = os.getenv('GMAIL_SENDER', '')  # cuenta remitente dedicada, p. ej. tutorias.ih@gmail.com
GMAIL_CLIENT_ID = os.getenv('GMAIL_CLIENT_ID', '')
GMAIL_CLIENT_SECRET = os.getenv('GMAIL_CLIENT_SECRET', '')
GMAIL_REFRESH_TOKEN = os.getenv('GMAIL_REFRESH_TOKEN', '')
# Correos del monitoreo del VPS (deploy/monitor.sh). Lista separada por comas.
ALERT_EMAIL = os.getenv('ALERT_EMAIL', '')
# Dirección pública del front, para el enlace "Ver mi tutoría" de los correos (opcional).
APP_URL = os.getenv('APP_URL', '').rstrip('/')

# OAuth / MCP (solo lectura). En producción: https://<API_DOMAIN> y https://<API_DOMAIN>/mcp
MCP_OAUTH_ISSUER = os.getenv('MCP_OAUTH_ISSUER', '').rstrip('/')
MCP_RESOURCE_URL = os.getenv('MCP_RESOURCE_URL', '').rstrip('/')
API_DOMAIN = os.getenv('API_DOMAIN', '').strip()
