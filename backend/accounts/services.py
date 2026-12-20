"""Ingreso y registro.

Flujo (igual para Google y para el ingreso por correo de desarrollo):
1. Llega un correo verificado.
2. Si ya existe la cuenta, se entregan los tokens JWT.
3. Si no, se devuelve un `sign_up_token` firmado (válido 30 min) para que la
   persona acepte el tratamiento de datos y complete su perfil en /accounts/register/.
Ninguna cuenta de Google es administradora. Solo el administrador local (`is_local_admin`,
creado con `create_local_admin`) tiene `is_admin=True`.
"""
from datetime import time

from django.conf import settings
from django.contrib.auth import authenticate
from django.core.cache import cache
from django.core import signing
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework_simplejwt.tokens import RefreshToken

from config.errors import DomainError

from . import audit
from .models import Account, AdminAuditLog

SIGN_UP_SALT = 'ih.sign-up'
SIGN_UP_MAX_AGE = 30 * 60


def tokens_for(account: Account) -> dict:
    refresh = RefreshToken.for_user(account)
    return {'access': str(refresh.access_token), 'refresh': str(refresh)}


def assert_institutional(email: str) -> str:
    email = email.strip().lower()
    local, _, domain = email.partition('@')
    if not local or domain != settings.INSTITUTIONAL_DOMAIN:
        raise DomainError('EMAIL_DOMAIN', f'{email} no es una cuenta de la Nacional. Usa tu correo @unal.edu.co.')
    return email


def start_sign_in(email: str, full_name: str = '') -> dict:
    email = assert_institutional(email)
    account = Account.objects.filter(email=email).first()
    if account:
        if not account.is_active:
            raise DomainError('INACTIVE', 'Tu cuenta está desactivada. Escribe a la administración.', status.HTTP_403_FORBIDDEN)
        # Solo el administrador local puede tener is_admin. Quita el permiso si una cuenta de correo lo tenía.
        if account.is_admin and not account.is_local_admin:
            account.is_admin = False
            account.save(update_fields=['is_admin'])
        return tokens_for(account)
    token = signing.dumps({'email': email, 'name': full_name}, salt=SIGN_UP_SALT)
    return {'sign_up_required': True, 'sign_up_token': token, 'full_name': full_name, 'institutional_email': email}


@transaction.atomic
def complete_sign_up(*, sign_up_token: str, full_name: str, faculty: str | None,
                     interest_categories, consent: bool) -> Account:
    try:
        data = signing.loads(sign_up_token, salt=SIGN_UP_SALT, max_age=SIGN_UP_MAX_AGE)
    except signing.BadSignature:
        raise DomainError('SIGN_UP_EXPIRED', 'Vuelve a ingresar para crear tu cuenta.')
    if not consent:
        raise DomainError('CONSENT', 'Necesitamos tu autorización de tratamiento de datos para crear la cuenta.')
    if Account.objects.filter(email=data['email']).exists():
        raise DomainError('EMAIL_TAKEN', 'Ya existe una cuenta con ese correo. Ingresa de nuevo.', status.HTTP_409_CONFLICT)

    account = Account(
        username=data['email'], email=data['email'], full_name=full_name.strip(),
        faculty=faculty or '', data_consent_at=timezone.now(),
    )
    account.set_unusable_password()
    account.save()
    account.interest_categories.set(interest_categories or [])
    return account


def verify_google_credential(credential: str) -> tuple[str, str]:
    """Verifica la firma del ID token con las llaves públicas de Google."""
    client_ids = settings.GOOGLE_CLIENT_IDS
    if not client_ids:
        raise DomainError('GOOGLE_DISABLED', 'El ingreso con Google no está configurado en el servidor.',
                          status.HTTP_503_SERVICE_UNAVAILABLE)
    from google.auth.transport import requests as google_requests
    from google.oauth2 import id_token

    try:
        claims = id_token.verify_oauth2_token(credential, google_requests.Request())
    except ValueError:
        raise DomainError('BAD_TOKEN', 'Google no devolvió una sesión válida. Intenta de nuevo.')
    if claims.get('aud') not in client_ids:
        raise DomainError('BAD_TOKEN', 'Google no devolvió una sesión válida. Intenta de nuevo.')
    if claims.get('hd') != settings.INSTITUTIONAL_DOMAIN or not claims.get('email_verified'):
        raise DomainError('EMAIL_DOMAIN', 'Ingresa con tu correo @unal.edu.co.')
    return claims['email'], claims.get('name', '')


LOCAL_ADMIN_EMAIL_DOMAIN = 'admin.local'
LOCAL_ADMIN_USERNAME_MAX = 150  # largo máximo del campo `username` de Account
LOCAL_ADMIN_MIN_PASSWORD = 12
# Teléfono de ejemplo (no es de nadie). Lo ponen los comandos create_local_admin y create_demo_account, no el seed.
EXAMPLE_PHONE = '300 123 4567'
# Tope de fallos por usuario, sin importar la IP: el límite por IP de la vista se puede esquivar
# cambiando encabezados, y aquí hay una sola cuenta que proteger.
LOGIN_MAX_FAILURES = 10
LOGIN_LOCK_SECONDS = 15 * 60
DEMO_EMAIL = 'prueba@unal.edu.co'  # cuenta de prueba de Camilo: la crea y la actualiza create_demo_account
DEMO_MIN_PASSWORD = 6  # solo para la cuenta demo, que no tiene privilegios; el administrador sigue en 12


def local_role(account: Account) -> str | None:
    """Qué puede hacer una cuenta con el ingreso local: 'admin', 'demo' o None (no entra).

    Admin y demo son excluyentes: la cuenta demo nunca tiene `is_admin` ni `is_local_admin`.
    """
    if not account.is_active:
        return None
    if account.is_local_admin and account.is_admin:
        return 'admin'
    if account.is_local_demo and not account.is_admin and not account.is_local_admin:
        return 'demo'
    return None


def local_sign_in(username: str, password: str) -> dict:
    """Ingreso con usuario y contraseña (sin Google): administrador local o cuenta demo.

    Ambos pasan por la misma protección: el tope de fallos por usuario, el mismo error si el usuario no
    existe, la contraseña es incorrecta o la cuenta no puede usar este ingreso. Ambos quedan auditados.
    La cuenta demo entra con permisos normales: /api/admin/* le responde 403.
    """
    username = (username or '').strip().lower()[:150]
    key = f'admin-login-failures:{username}'
    if cache.get(key, 0) >= LOGIN_MAX_FAILURES:
        raise DomainError('TOO_MANY_ATTEMPTS', 'Demasiados intentos. Espera unos minutos y vuelve a intentar.',
                          status.HTTP_429_TOO_MANY_REQUESTS)
    account = authenticate(username=username, password=password or '')
    role = local_role(account) if account is not None else None
    if role is None:
        cache.add(key, 0, LOGIN_LOCK_SECONDS)
        try:
            cache.incr(key)
        except ValueError:  # la clave venció entre add e incr
            cache.set(key, 1, LOGIN_LOCK_SECONDS)
        raise DomainError('BAD_CREDENTIALS', 'Usuario o contraseña incorrectos.', status.HTTP_401_UNAUTHORIZED)
    cache.delete(key)
    audit.record(account, AdminAuditLog.Action.LOCAL_LOGIN if role == 'admin' else AdminAuditLog.Action.DEMO_LOGIN)
    return tokens_for(account)



def _local_admin_identity(username: str) -> tuple[str, str]:
    """Devuelve (usuario, correo) para un administrador local.

    El usuario puede ser un nombre simple (queda con correo interno `<usuario>@admin.local`)
    o un correo (p. ej. admin@inteligenciahumana.co), que sirve también como correo de la cuenta.
    """
    username = username.strip().lower()
    if '@' in username:
        try:
            validate_email(username)
        except ValidationError:
            raise DomainError('INVALID', 'El correo del administrador no es válido.')
        if len(username) > LOCAL_ADMIN_USERNAME_MAX:
            raise DomainError('INVALID', f'El correo no puede tener más de {LOCAL_ADMIN_USERNAME_MAX} caracteres.')
        return username, username
    if not username or not username.replace('_', '').replace('-', '').replace('.', '').isalnum():
        raise DomainError('INVALID', 'El usuario solo puede tener letras, números, punto, guion y guion bajo, '
                                     'o ser un correo válido.')
    return username, f'{username}@{LOCAL_ADMIN_EMAIL_DOMAIN}'


@transaction.atomic
def create_local_admin(username: str, password: str, phone: str | None = None) -> tuple[Account, bool]:
    """Crea (o actualiza la contraseña de) un administrador local. Devuelve (cuenta, creada).

    Si `phone` no es None, lo guarda; si es None, no toca el teléfono.
    """
    username, email = _local_admin_identity(username)
    if len(password) < LOCAL_ADMIN_MIN_PASSWORD:
        raise DomainError('WEAK_PASSWORD', f'La contraseña debe tener al menos {LOCAL_ADMIN_MIN_PASSWORD} caracteres.')
    existing = Account.objects.filter(username=username).first()
    if existing is not None and not existing.is_local_admin:
        raise DomainError('USERNAME_TAKEN', f'El usuario {username} ya pertenece a una cuenta que no es de administración.',
                          status.HTTP_409_CONFLICT)
    if existing is None and Account.objects.filter(email=email).exists():
        raise DomainError('EMAIL_TAKEN', f'El correo {email} ya pertenece a otra cuenta.', status.HTTP_409_CONFLICT)
    account = existing or Account(username=username, email=email, full_name='Administración')
    account.is_local_admin = account.is_admin = account.is_staff = account.is_superuser = True
    account.is_active = True
    if phone is not None:
        account.phone = phone
    account.set_password(password)
    account.save()
    return account, existing is None


DEMO_NAME = 'Prueba Demo'
DEMO_PROFILE = {
    'faculty': 'Ingeniería', 'program': 'Ingeniería de Sistemas', 'semester': 5,
    'bio': 'Cuenta de prueba para revisar la plataforma. Sus tutorías son gratuitas y no tienen privilegios.',
    'subjects': ['Programación', 'Cálculo diferencial'],
}


@transaction.atomic
def ensure_demo_account(password: str | None = None, phone: str | None = None) -> tuple[Account, bool]:
    """Crea o actualiza la cuenta demo `DEMO_EMAIL` como tutora validada, con perfil completo.

    Siempre sin privilegios de administración. Si `password` es None, no cambia la contraseña
    (el seed no la conoce). Si `phone` no es None, lo guarda; si no, el teléfono queda como está.
    Devuelve (cuenta, creada). Una cuenta normal con ese correo no se convierte.
    """
    from catalog.models import Subject
    from .models import AvailabilitySlot, TutorProfile

    if password is not None and len(password) < DEMO_MIN_PASSWORD:
        raise DomainError('WEAK_PASSWORD', f'La contraseña de la cuenta de prueba debe tener al menos {DEMO_MIN_PASSWORD} caracteres.')
    account = Account.objects.filter(email=DEMO_EMAIL).first()
    if account is not None and not account.is_local_demo:
        raise DomainError('EMAIL_TAKEN', f'{DEMO_EMAIL} ya pertenece a una cuenta que no es de prueba.', status.HTTP_409_CONFLICT)
    subjects = list(Subject.objects.filter(name__in=DEMO_PROFILE['subjects']))
    if len(subjects) != len(DEMO_PROFILE['subjects']):
        raise DomainError('CATALOG', 'Falta cargar el catálogo de materias (loaddata catalog).')

    created = account is None
    if created:
        account = Account(username=DEMO_EMAIL, email=DEMO_EMAIL, is_local_demo=True,
                          data_consent_at=timezone.now())
        account.set_unusable_password()
    account.full_name = DEMO_NAME
    account.faculty = DEMO_PROFILE['faculty']
    account.program = DEMO_PROFILE['program']
    account.semester = DEMO_PROFILE['semester']
    if phone is not None:
        account.phone = phone
    account.is_admin = account.is_local_admin = account.is_staff = account.is_superuser = False
    account.is_active = True
    if password is not None:
        account.set_password(password)
    account.save()

    profile, _ = TutorProfile.objects.update_or_create(
        account=account, defaults={'bio': DEMO_PROFILE['bio'], 'active': True,
                                   'approval_status': TutorProfile.Approval.APPROVED})
    profile.subjects.set(subjects)
    # Disponible todos los días de 8:00 a 22:00: cubre las ofertas de prueba (ver seed_demo).
    profile.availability.all().delete()
    AvailabilitySlot.objects.bulk_create(
        AvailabilitySlot(tutor_profile=profile, weekday=day, start_time=time(8, 0), end_time=time(22, 0))
        for day in range(7))
    return account, created


def get_tutor(account_id) -> Account:
    tutor = get_object_or_404(Account, pk=account_id, is_active=True)
    if not tutor.is_active_tutor:
        raise DomainError('NOT_TUTOR', 'Esa persona no tiene un perfil de tutor activo.')
    return tutor
