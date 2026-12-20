"""Chat de una tutoría: quién puede escribir y qué datos sensibles se ocultan.

El chat es para coordinar la tutoría. Los datos de contacto y las claves no deben circular por
aquí: se reemplazan por un aviso antes de guardar el mensaje, así nunca quedan en la base de datos.
"""
import re

from django.db import transaction
from rest_framework import status

from accounts.models import Account
from config.errors import DomainError
from payments.guard import payment_pending

from .models import SessionMessage, TutoringSession

MAX_LENGTH = 500
PAGE = 100

# Correo: parte local, '@' y dominio con al menos un punto. Se revisa a mano, sin regex,
# porque `[\w.+-]+@...` vuelve a recorrer la parte local desde cada posición y eso es
# cuadrático con textos largos sin '@' (alerta de CodeQL py/polynomial-redos).
# Redes y mensajería: llevan la conversación (y los pagos) fuera de la plataforma.
_CONTACT_LINK = re.compile(
    r'(?:https?://)?(?:www\.)?(?:wa\.me|api\.whatsapp\.com|chat\.whatsapp\.com|t\.me|telegram\.me|'
    r'instagram\.com|facebook\.com|fb\.me|discord\.gg|snapchat\.com)\S*', re.I)
# Claves y datos de tarjeta dichos con palabras: "mi clave es 1234", "cvv: 123".
_SECRET = re.compile(r'\b(contrase[ñn]a|clave|password|pin|cvv|cvc|token)\b(\s*(?:es|:|=)\s*|\s+)(\S+)', re.I)
# Corridas de 7 o más dígitos (teléfonos, cédulas, tarjetas, cuentas), con espacios, puntos, guiones o paréntesis.
_LONG_NUMBER = re.compile(r'(?<![\w/])[+(]{0,2}\d(?:[\s.\-()]{0,2}\d){6,}(?![\w/])')
_ISO_DATE = re.compile(r'^\d{4}-\d{2}-\d{2}$')

HIDDEN_EMAIL = '[correo oculto]'
HIDDEN_LINK = '[enlace oculto]'
HIDDEN_SECRET = '[dato privado oculto]'
HIDDEN_NUMBER = '[número oculto]'
HIDDEN_CARD = '[número de tarjeta oculto]'
NOTICE = 'Ocultamos datos personales (teléfono, correo, claves o números largos) para cuidarte. Coordinen la tutoría desde aquí.'


def _mask_number(match: re.Match) -> str:
    text = match.group(0)
    if _ISO_DATE.match(text):
        return text
    digits = re.sub(r'\D', '', text)
    return HIDDEN_CARD if 13 <= len(digits) <= 19 else HIDDEN_NUMBER


def _is_word_char(ch: str) -> bool:
    return ch == '_' or ch.isalnum()


def _domain_end(text: str, start: int) -> int | None:
    """Fin del dominio `[\w-]+(\.[\w-]+)+` que empieza en start, o None si no hay.

    Equivale a la regex: etiquetas de caracteres de palabra o guion separadas por
    puntos, al menos dos etiquetas, y se toma el prefijo válido más largo.
    """
    i = start
    labels = 0
    last_good = None
    while i < len(text):
        label_start = i
        while i < len(text) and (_is_word_char(text[i]) or text[i] == '-'):
            i += 1
        if i == label_start:
            break
        labels += 1
        if labels >= 2:
            last_good = i
        if i < len(text) and text[i] == '.':
            i += 1
            continue
        break
    return last_good


def _mask_emails(text: str) -> str:
    """Reemplaza correos por HIDDEN_EMAIL. Mismo resultado que `[\\w.+-]+@[\\w-]+(?:\\.[\\w-]+)+` con re.sub.

    Cada '@' se revisa una vez: se retrocede por su parte local (sin pasar del fin
    del correo anterior ni de otro '@', que no es carácter local) y se busca el
    dominio a mano. Cada carácter se recorre un número acotado de veces.
    """
    parts: list[str] = []
    last = 0  # fin del último correo oculto: lo que sigue ya no puede formar parte de otro
    for end, ch in enumerate(text):
        if ch != '@' or end < last:
            continue
        start = end
        while start > last and (_is_word_char(text[start - 1]) or text[start - 1] in '.+-'):
            start -= 1
        if start == end:
            continue
        domain_end = _domain_end(text, end + 1)
        if domain_end is None:
            continue
        parts.append(text[last:start])
        parts.append(HIDDEN_EMAIL)
        last = domain_end
    parts.append(text[last:])
    return ''.join(parts)


def mask_sensitive(text: str) -> tuple[str, bool]:
    """Devuelve (texto sin datos sensibles, si se ocultó algo)."""
    clean = _mask_emails(text)
    clean = _CONTACT_LINK.sub(HIDDEN_LINK, clean)
    clean = _SECRET.sub(lambda m: f'{m.group(1)}{m.group(2)}{HIDDEN_SECRET}', clean)
    clean = _LONG_NUMBER.sub(_mask_number, clean)
    return clean, clean != text


def _participant_session(actor: Account, session_id: int) -> TutoringSession:
    session = TutoringSession.objects.get(pk=session_id)
    if not session.participants.filter(account=actor).exists():
        raise DomainError('FORBIDDEN', 'No participas en esta tutoría.', status.HTTP_403_FORBIDDEN)
    if payment_pending(session, actor):
        # Sin pago no hay chat: ni leer ni escribir (ver payments/guard.py).
        raise DomainError('PAYMENT_REQUIRED', 'Paga la tutoría para usar su chat.', status.HTTP_409_CONFLICT)
    return session


def list_messages(actor: Account, session_id: int, after: int = 0) -> list[SessionMessage]:
    """Mensajes en orden. `after` es el id del último que ya se tiene (para pedir solo los nuevos)."""
    session = _participant_session(actor, session_id)
    qs = session.messages.select_related('sender').filter(id__gt=after)
    if after:
        return list(qs[:PAGE])
    return list(reversed(list(qs.order_by('-id')[:PAGE])))  # los últimos PAGE, de más viejo a más nuevo


@transaction.atomic
def send_message(actor: Account, session_id: int, body: str) -> SessionMessage:
    session = _participant_session(actor, session_id)
    if session.status != TutoringSession.Status.SCHEDULED:
        raise DomainError('CHAT_CLOSED', 'El chat se cierra cuando la tutoría termina o se cancela.')
    body = (body or '').strip()
    if not body:
        raise DomainError('INVALID', 'Escribe un mensaje.')
    if len(body) > MAX_LENGTH:
        raise DomainError('INVALID', f'El mensaje puede tener hasta {MAX_LENGTH} caracteres.')
    clean, filtered = mask_sensitive(body)
    return SessionMessage.objects.create(session=session, sender=actor, body=clean, was_filtered=filtered)
