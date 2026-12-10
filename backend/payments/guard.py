"""Una tutoría con precio no se usa antes de pagarla.

Regla: si el aprendiz es una cuenta real (no demo), la tutoría cuesta y está programada, y no tiene un pago
aprobado vigente, esa tutoría no da acceso a su chat, a su calendario ni a proponer un nuevo horario.
Las cuentas demo quedan fuera: sus datos de ejemplo no cobran.

Lo usan los servicios (chat y reprogramación, que devuelven 409 PAYMENT_REQUIRED) y la agenda (que marca
`payment_required` en cada tutoría para que el front oculte calendario, chat y reprogramación).
"""
from tutoring.models import SessionParticipant, TutoringSession
from tutoring.synthetic import DEMO_EMAIL_PREFIX

from .models import Payment


def is_real_account(account) -> bool:
    return not account.email.lower().startswith(DEMO_EMAIL_PREFIX)


def payment_pending_ids(session_ids, account) -> set[int]:
    """Ids de las tutorías (de `session_ids`) en las que `account` es aprendiz real y aún no pagó.

    Una consulta por cada paso, sin importar cuántas tutorías se pidan.
    """
    ids = list(session_ids)
    if not ids or not is_real_account(account):
        return set()
    as_learner = set(SessionParticipant.objects.filter(
        session_id__in=ids, account=account, role=SessionParticipant.Role.LEARNER,
    ).values_list('session_id', flat=True))
    priced = set(TutoringSession.objects.filter(
        pk__in=as_learner, status=TutoringSession.Status.SCHEDULED, post__price__gt=0,
    ).values_list('pk', flat=True))
    if not priced:
        return set()
    paid = set(Payment.objects.filter(
        session_id__in=priced, payer=account, status=Payment.Status.APPROVED, refund_status=Payment.Refund.NONE,
    ).values_list('session_id', flat=True))
    return priced - paid


def payment_pending(session: TutoringSession, account) -> bool:
    return session.pk in payment_pending_ids([session.pk], account)
