"""Cola de correos de las solicitudes de pago.

Cada cambio de estado escribe su correo en la misma transacción (si el cambio se revierte, el correo tampoco
existe). Quien envía es `manage.py send_payout_emails`, no la petición web. Sin credenciales de Gmail no se
envía nada y los correos siguen en cola.
"""
import logging
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.db.models import F, Q
from django.utils import timezone

from notifications import gmail
from notifications.services import is_demo

from . import payout_email_html
from .models import PayoutEmail

log = logging.getLogger(__name__)
S = PayoutEmail.Status
MAX_ATTEMPTS = 5
CLAIM_TIMEOUT = timedelta(minutes=15)  # un envío "en curso" más viejo que esto se da por perdido


def enqueue(payout, recipient, subject: str, body: str, dedupe_key: str) -> PayoutEmail | None:
    """Encola un correo. No encola si la persona no tiene correo, es cuenta de demostración o ya existe."""
    if not recipient.email or is_demo(recipient.email):
        return None
    try:
        with transaction.atomic():
            row, new = PayoutEmail.objects.get_or_create(
                dedupe_key=dedupe_key[:120],
                defaults={'payout': payout, 'recipient': recipient, 'to_email': recipient.email,
                          'subject': subject[:200], 'body': body})
    except IntegrityError:  # otra transacción lo encoló al mismo tiempo
        return None
    return row if new else None


def deliver_due(now=None, limit: int = 100, sender=None) -> dict:
    """Envía los correos en cola. Devuelve un resumen con cuántos salieron, reintentarán o fallaron."""
    now = now or timezone.now()
    stale = now - CLAIM_TIMEOUT
    report = {'configured': True, 'sent': 0, 'retry': 0, 'failed': 0, 'waiting': 0}
    due = PayoutEmail.objects.filter(Q(status=S.PENDING) | Q(status=S.SENDING, claimed_at__lt=stale))
    if not gmail.is_configured():
        report.update(configured=False, waiting=due.count())
        return report
    sender = sender or gmail.GmailSender()
    for pk in list(due.order_by('id').values_list('pk', flat=True)[:limit]):
        claimed = PayoutEmail.objects.filter(
            Q(status=S.PENDING) | Q(status=S.SENDING, claimed_at__lt=stale), pk=pk,
        ).update(status=S.SENDING, claimed_at=now, attempts=F('attempts') + 1)
        if not claimed:
            continue
        row = PayoutEmail.objects.get(pk=pk)
        try:
            html_body = payout_email_html.html_for_row(row)
            message_id = sender.send(row.to_email, row.subject, row.body, html_body=html_body or None)
        except gmail.GmailAuthError as e:
            # Credenciales malas: no tiene sentido gastar intentos de todos los correos.
            PayoutEmail.objects.filter(pk=pk).update(status=S.PENDING, last_error=str(e)[:200],
                                                     attempts=F('attempts') - 1)  # este intento no cuenta
            report.update(configured=False, waiting=due.count())
            log.warning('payout emails: credenciales de Gmail rechazadas')
            break
        except gmail.GmailError as e:
            retry = e.retryable and row.attempts < MAX_ATTEMPTS
            PayoutEmail.objects.filter(pk=pk).update(status=S.PENDING if retry else S.FAILED, last_error=str(e)[:200])
            report['retry' if retry else 'failed'] += 1
            continue
        PayoutEmail.objects.filter(pk=pk).update(status=S.SENT, sent_at=timezone.now(), last_error='',
                                                 provider_message_id=str(message_id)[:80])
        report['sent'] += 1
    return report
