"""Escucha a tutoring y deja los correos en la cola, dentro de la misma transacción.

Nada aquí llama a Gmail: un fallo de correo jamás debe romper agendar, cancelar o reprogramar.
"""
import logging
from functools import wraps

from django.db import transaction
from django.dispatch import receiver

from tutoring import signals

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
def on_sessions_cancelled(sender, session_ids, **kwargs):
    for session_id in session_ids:
        services.notify_cancelled(session_id)


@receiver(signals.sessions_cancelled)
@_isolated
def inbox_sessions_cancelled(sender, session_ids, actor_id=None, **kwargs):
    inbox.on_sessions_cancelled(session_ids, actor_id)


@receiver(signals.learner_left)
@_isolated
def on_learner_left(sender, session_id, account_id, **kwargs):
    services.notify_cancelled(session_id, [account_id])  # solo a quien entregó el cupo: la tutoría sigue para los demás


@receiver(signals.learner_left)
@_isolated
def inbox_learner_left(sender, session_id, account_id, **kwargs):
    inbox.on_learner_left(session_id, account_id)


@receiver(signals.session_rescheduled)
@_isolated
def inbox_session_rescheduled(sender, session_id, **kwargs):
    inbox.on_session_rescheduled(session_id)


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


@receiver(signals.session_rescheduled)
@_isolated
def on_session_rescheduled(sender, session_id, old_starts_at, old_ends_at, **kwargs):
    services.notify_rescheduled(session_id, old_starts_at, old_ends_at)
