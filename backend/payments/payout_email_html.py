"""HTML de correos de pago en cola (regenerado al enviar para no duplicar en la base de datos)."""
from accounts.models import Account

from . import payout_messages
from .models import PayoutEmail, PayoutRequest


def _pending_opinions(payout: PayoutRequest) -> int:
    from .payouts import _missing_reviewers  # import local para evitar ciclo al cargar el módulo

    return len(_missing_reviewers(payout))


def html_for_row(row: PayoutEmail) -> str:
    payout = PayoutRequest.objects.select_related('session__post__subject', 'tutor').get(pk=row.payout_id)
    key = row.dedupe_key
    if key.startswith('payout-opinion:'):
        learner_id = int(key.rsplit(':', 1)[-1])
        learner = Account.objects.get(pk=learner_id)
        return payout_messages.opinion_request(payout, learner).html
    if not key.startswith('payout:'):
        return ''
    parts = key.split(':')
    if len(parts) < 3:
        return ''
    status = parts[2]
    valid = {s.value for s in PayoutRequest.Status}
    if status not in valid:
        return ''
    pending = _pending_opinions(payout) if status == PayoutRequest.Status.PENDING_OPINIONS else 0
    return payout_messages.for_tutor(payout, status, pending).html