"""Ingreso y registro.

Flujo (igual para Google y para el ingreso por correo de desarrollo):
1. Llega un correo verificado.
2. Si ya existe la cuenta, se entregan los tokens JWT.
3. Si no, se devuelve un `sign_up_token` firmado (válido 30 min) para que la
   persona acepte el tratamiento de datos y complete su perfil en /accounts/register/.
Los correos de `ADMIN_EMAILS` quedan con `is_admin=True` al ingresar o registrarse.
"""
from django.conf import settings
from django.core import signing
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework_simplejwt.tokens import RefreshToken

from config.errors import DomainError

from .models import Account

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


def is_admin_email(email: str) -> bool:
    return email.strip().lower() in settings.ADMIN_EMAILS


def start_sign_in(email: str, full_name: str = '') -> dict:
    email = assert_institutional(email)
    account = Account.objects.filter(email=email).first()
    if account:
        if not account.is_active:
            raise DomainError('INACTIVE', 'Tu cuenta está desactivada. Escribe a la administración.', status.HTTP_403_FORBIDDEN)
        if is_admin_email(email) and not account.is_admin:
            account.is_admin = True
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
        faculty=faculty or '', data_consent_at=timezone.now(), is_admin=is_admin_email(data['email']),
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


# Cuenta de demostración que el botón "Entrar como Valeria" usa. Fija: el cliente no elige el correo.
DEMO_SIGN_IN_EMAIL = 'demo.vrojas@unal.edu.co'


def demo_sign_in() -> dict:
    """Tokens de la cuenta demo de Valeria, solo si los datos sintéticos están activos.

    Nunca toca cuentas reales: el correo es fijo, la cuenta debe empezar con `demo.` y el
    servidor no acepta ningún correo como parámetro.
    """
    from tutoring import synthetic  # import local: accounts no depende de tutoring al cargar

    if not synthetic.is_enabled():
        raise DomainError('DEMO_DISABLED', 'Los datos de demostración no están activos en este servidor.',
                          status.HTTP_404_NOT_FOUND)
    account = Account.objects.filter(email=DEMO_SIGN_IN_EMAIL, is_active=True).first()
    if account is None or not account.email.startswith(synthetic.DEMO_EMAIL_PREFIX):
        raise DomainError('DEMO_NOT_FOUND', 'La cuenta de demostración no existe. Activa los datos de prueba.',
                          status.HTTP_404_NOT_FOUND)
    return tokens_for(account)


def get_tutor(account_id) -> Account:
    tutor = get_object_or_404(Account, pk=account_id, is_active=True)
    if not tutor.is_active_tutor:
        raise DomainError('NOT_TUTOR', 'Esa persona no tiene un perfil de tutor activo.')
    return tutor
