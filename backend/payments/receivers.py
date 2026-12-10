"""Escucha las cancelaciones de tutoring y deja los pagos aprobados por reembolsar."""
from django.dispatch import receiver

from tutoring import signals

from . import services


@receiver(signals.sessions_cancelled)
def on_sessions_cancelled(sender, session_ids, **kwargs):
    services.refund_for_sessions(session_ids)


@receiver(signals.learner_left)
def on_learner_left(sender, session_id, account_id, **kwargs):
    services.refund_for_learner(session_id, account_id)
