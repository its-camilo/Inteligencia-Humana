"""Escucha las cancelaciones y las entregas de cupo de tutoring. Solo deja los pagos "por reembolsar"."""
from django.dispatch import receiver

from tutoring import signals

from . import services


@receiver(signals.sessions_cancelled)
def on_sessions_cancelled(sender, session_ids, **kwargs):
    services.refund_for_sessions(session_ids)


@receiver(signals.seat_given_up)
def on_seat_given_up(sender, account_id, response_ids, session_id, **kwargs):
    services.refund_for_seat(account_id, response_ids, session_id)
