"""Envío por Gmail API desde una cuenta remitente dedicada.

Documentación usada:
- Enviar: https://developers.google.com/gmail/api/guides/sending  (POST users.messages.send, cuerpo {"raw": base64url})
- Refrescar el token: https://developers.google.com/identity/protocols/oauth2/web-server#offline
  (POST https://oauth2.googleapis.com/token, grant_type=refresh_token)

El permiso que necesita el refresh token es solo `https://www.googleapis.com/auth/gmail.send`.
Las credenciales salen de variables de entorno (config/settings.py). Nada de aquí imprime ni guarda secretos.
"""
import base64
import logging
import time
from email.message import EmailMessage
from email.utils import formataddr

import requests
from django.conf import settings

log = logging.getLogger(__name__)

TOKEN_URL = 'https://oauth2.googleapis.com/token'
SEND_URL = 'https://gmail.googleapis.com/gmail/v1/users/me/messages/send'
TIMEOUT_SECONDS = 10
SENDER_NAME = 'Inteligencia Humana'
# Razones de 403 que son límites de uso (se reintentan); cualquier otro 403 es un problema de permisos.
RATE_LIMIT_REASONS = {'rateLimitExceeded', 'userRateLimitExceeded', 'dailyLimitExceeded', 'quotaExceeded'}


class GmailError(Exception):
    """Un envío falló. `retryable` dice si vale la pena volver a intentarlo con el mismo correo."""

    def __init__(self, message: str, retryable: bool):
        super().__init__(message)
        self.retryable = retryable


class GmailAuthError(GmailError):
    """Las credenciales o permisos no sirven. Es un problema de configuración, no del correo: no gasta intentos."""

    def __init__(self, message: str):
        super().__init__(message, retryable=False)


def missing_settings() -> list[str]:
    names = ('GMAIL_SENDER', 'GMAIL_CLIENT_ID', 'GMAIL_CLIENT_SECRET', 'GMAIL_REFRESH_TOKEN')
    return [n for n in names if not getattr(settings, n, '')]


def is_configured() -> bool:
    return not missing_settings()


def _error_reason(response) -> str:
    try:
        body = response.json()
        error = body.get('error')
        if isinstance(error, dict):
            return str((error.get('errors') or [{}])[0].get('reason', ''))
        return str(error or '')
    except (ValueError, AttributeError, IndexError, TypeError):
        return ''


class GmailSender:
    """Guarda el access token en memoria (dura ~1 hora) para no pedirlo en cada correo."""

    def __init__(self):
        self._token = ''
        self._expires_at = 0.0

    def _access_token(self) -> str:
        if self._token and time.monotonic() < self._expires_at - 60:
            return self._token
        try:
            r = requests.post(TOKEN_URL, timeout=TIMEOUT_SECONDS, data={
                'client_id': settings.GMAIL_CLIENT_ID, 'client_secret': settings.GMAIL_CLIENT_SECRET,
                'refresh_token': settings.GMAIL_REFRESH_TOKEN, 'grant_type': 'refresh_token'})
        except requests.RequestException as e:
            raise GmailError(f'Google no respondió al renovar el token: {type(e).__name__}', retryable=True)
        if r.status_code in (400, 401):  # invalid_grant, invalid_client...: el token se revocó o está mal copiado
            raise GmailAuthError(f'Google rechazó las credenciales de Gmail ({_error_reason(r) or r.status_code}).')
        if r.status_code != 200:
            raise GmailError(f'Google respondió {r.status_code} al renovar el token.', retryable=True)
        try:
            data = r.json()
            self._token, self._expires_at = data['access_token'], time.monotonic() + int(data.get('expires_in', 3600))
        except (ValueError, KeyError, TypeError):
            raise GmailError('Respuesta de Google no válida al renovar el token.', retryable=True)
        return self._token

    def send(self, to: str, subject: str, body: str, *, html_body: str | None = None) -> str:
        """Envía multipart/alternative (texto plano + HTML opcional). Devuelve el id del mensaje en Gmail."""
        message = EmailMessage()
        try:
            message['From'] = formataddr((SENDER_NAME, settings.GMAIL_SENDER))
            message['To'] = to
            message['Subject'] = ' '.join(subject.split())  # una sola línea: sin saltos que abran otro encabezado
            message['Auto-Submitted'] = 'auto-generated'
        except ValueError:
            raise GmailError('Dirección o asunto no válidos.', retryable=False)
        message.set_content(body)
        if html_body:
            message.add_alternative(html_body, subtype='html')
        raw = base64.urlsafe_b64encode(message.as_bytes()).decode('ascii')

        for attempt in (1, 2):
            token = self._access_token()
            try:
                r = requests.post(SEND_URL, json={'raw': raw}, timeout=TIMEOUT_SECONDS,
                                  headers={'Authorization': f'Bearer {token}'})
            except requests.RequestException as e:
                raise GmailError(f'Gmail no respondió: {type(e).__name__}', retryable=True)
            if r.status_code == 401 and attempt == 1:
                self._token = ''  # el token venció antes de lo previsto: se renueva y se intenta una vez más
                continue
            break
        if r.status_code == 200:
            try:
                return str(r.json().get('id', ''))[:80]
            except ValueError:
                return ''
        reason = _error_reason(r)
        if r.status_code in (401, 403) and reason not in RATE_LIMIT_REASONS:
            raise GmailAuthError(f'Gmail rechazó el permiso ({r.status_code} {reason}).'.strip())
        retryable = r.status_code in (403, 429) or r.status_code >= 500
        raise GmailError(f'Gmail respondió {r.status_code} {reason}'.strip(), retryable=retryable)
