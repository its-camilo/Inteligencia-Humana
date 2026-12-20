"""Escucha a tutoring y deja los correos en la cola, dentro de la misma transacción.

Nada aquí llama a Gmail: un fallo de correo jamás debe romper agendar o cancelar.
"""
import logging
from functools import wraps

from django.db import transaction
from django.dispatch import receiver

from tutoring import signals
from tutoring.models import TutoringSession

from . import inbox, services

log = logging.getLogger(__name__)


def _isolated(func):
    """Un error al encolar se registra y se descarta, sin deshacer la acción del usuario (savepoint)."""
    @wraps(func)
    def wrapper(*args, **kwargs):
        try:
            with transaction.atomic():
                func(*args, **kwargs)
        except Exception:  # noqa: BLE001
            log.exception('notifications: no se pudo encolar el correo')
    return wrapper


@receiver(signals.session_scheduled)
@_isolated
def on_session_scheduled(sender, session_id, account_ids, **kwargs):
    services.notify_scheduled(session_id, account_ids)


@receiver(signals.sessions_cancelled)
@_isolated
def on_sessions_cancelled(sender, session_ids, exit_account_id=None, actor_id=None, **kwargs):
    for session_id in session_ids:
        if exit_account_id is None:
            # Incluye a quien canceló/entregó el cupo: puede ya no ser participante (único aprendiz).
            ids = list(TutoringSession.objects.get(pk=session_id).participants.values_list('account_id', flat=True))
            if actor_id and actor_id not in ids:
                ids.append(actor_id)
            services.notify_cancelled(session_id, ids)
        else:
            # Cuenta que sale: el correo va a las otras personas de la tutoría, no a la cuenta que sale.
            others = list(TutoringSession.objects.get(pk=session_id).participants.exclude(
                account_id=exit_account_id).values_list('account_id', flat=True))
            services.notify_cancelled(session_id, others)


@receiver(signals.sessions_cancelled)
@_isolated
def inbox_sessions_cancelled(sender, session_ids, actor_id=None, exit_account_id=None, exit_kind=None, **kwargs):
    inbox.on_sessions_cancelled(session_ids, actor_id, exit_account_id, exit_kind)


@receiver(signals.learner_left)
@_isolated
def on_learner_left(sender, session_id, account_id, **kwargs):
    services.notify_seat_left(session_id, account_id)  # a quien entregó y al tutor: la tutoría sigue para los demás


@receiver(signals.learner_left)
@_isolated
def inbox_learner_left(sender, session_id, account_id, **kwargs):
    inbox.on_learner_left(session_id, account_id)


@receiver(signals.direct_request_created)
@_isolated
def inbox_direct_request(sender, post_id, **kwargs):
    inbox.on_direct_request(post_id)


@receiver(signals.post_responded)
@_isolated
def inbox_post_responded(sender, post_id, response_id, **kwargs):
    inbox.on_post_responded(post_id, response_id)


@receiver(signals.direct_request_answered)
@_isolated
def inbox_direct_request_answered(sender, post_id, accepted, **kwargs):
    inbox.on_direct_request_answered(post_id, accepted)


@receiver(signals.application_chosen)
@_isolated
def inbox_application_chosen(sender, post_id, accepted_response_id, rejected_response_ids, **kwargs):
    inbox.on_application_chosen(post_id, accepted_response_id, rejected_response_ids)


@receiver(signals.waitlist_promoted)
@_isolated
def inbox_waitlist_promoted(sender, post_id, account_id, **kwargs):
    inbox.on_waitlist_promoted(post_id, account_id)


@receiver(signals.attendance_appealed)
@_isolated
def inbox_attendance_appealed(sender, appeal_id, **kwargs):
    inbox.on_attendance_appealed(appeal_id)


@receiver(signals.attendance_appeal_resolved)
@_isolated
def inbox_attendance_appeal_resolved(sender, appeal_id, **kwargs):
    inbox.on_attendance_appeal_resolved(appeal_id)


@receiver(signals.paid_seat_refund_pending)
@_isolated
def inbox_paid_seat_refund_pending(sender, payment_id, account_id, post_id, **kwargs):
    inbox.on_paid_seat_refund_pending(payment_id, account_id, post_id)
