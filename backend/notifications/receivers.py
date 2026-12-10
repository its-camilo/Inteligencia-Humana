"""Escucha a tutoring y deja los correos en la cola, dentro de la misma transacción.

Nada aquí llama a Gmail: un fallo de correo jamás debe romper agendar, cancelar o reprogramar.
"""
import logging
from functools import wraps

from django.db import transaction
from django.dispatch import receiver

from tutoring import signals

from . import services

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


@receiver(signals.learner_left)
@_isolated
def on_learner_left(sender, session_id, account_id, **kwargs):
    services.notify_cancelled(session_id, [account_id])  # solo a quien entregó el cupo: la tutoría sigue para los demás


@receiver(signals.session_rescheduled)
@_isolated
def on_session_rescheduled(sender, session_id, old_starts_at, old_ends_at, **kwargs):
    services.notify_rescheduled(session_id, old_starts_at, old_ends_at)
