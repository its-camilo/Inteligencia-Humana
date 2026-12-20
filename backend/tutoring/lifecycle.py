"""Cierre de tutorías: de programada a realizada.

Hay dos caminos y sirven para lo mismo (historial, reputación y base de las reseñas):
- Automático: al pasar la hora de fin, la tutoría queda COMPLETED sin que nadie haga nada.
- Confirmado: ya empezada la tutoría, el tutor y al menos un aprendiz confirman que se hizo.
  En una oferta con varios aprendices basta con uno: no se deja la tutoría abierta por quien no responde.

No importa `services` (que sí importa este módulo) para no crear un ciclo.
"""
from functools import wraps

from django.db import transaction
from django.utils import timezone
from rest_framework import status

from accounts.models import Account
from config.cache import invalidate_public
from config.errors import DomainError

from .models import SessionParticipant, TutoringSession


def complete_due_sessions(now=None) -> int:
    """Pasa a COMPLETED las tutorías programadas cuya hora de fin ya pasó. Devuelve cuántas cerró.

    Se llama al leer la agenda y desde `manage.py close_sessions` (para un programador de tareas).
    Es una sola consulta y es idempotente: correrla dos veces no cambia nada la segunda vez.
    """
    now = now or timezone.now()
    closed = TutoringSession.objects.filter(
        status=TutoringSession.Status.SCHEDULED, post__ends_at__lt=now,
    ).update(status=TutoringSession.Status.COMPLETED, completed_at=now,
             completion=TutoringSession.Completion.AUTO)
    if closed:
        invalidate_public()  # la reputación (tutorías realizadas) sale en la búsqueda de tutores
    return closed


def closes_due_sessions(func):
    """Cierra las tutorías vencidas ANTES de empezar la transacción de `func`.

    Si se hiciera dentro y `func` fallara con un error de regla, la transacción se revertiría y
    el cierre automático se perdería junto con ella.
    """
    @wraps(func)
    def wrapper(*args, **kwargs):
        complete_due_sessions()
        return func(*args, **kwargs)
    return wrapper


@closes_due_sessions
@transaction.atomic
def confirm_session(actor: Account, session_id: int) -> TutoringSession:
    """El participante confirma que la tutoría se realizó. Con tutor + un aprendiz, queda COMPLETED."""
    session = TutoringSession.objects.select_for_update().select_related('post').get(pk=session_id)
    me = session.participants.filter(account=actor).first()
    if me is None:
        raise DomainError('FORBIDDEN', 'No participas en esta tutoría.', status.HTTP_403_FORBIDDEN)
    if session.status == TutoringSession.Status.CANCELLED:
        raise DomainError('STATE', 'Esta tutoría fue cancelada.')
    if session.status == TutoringSession.Status.COMPLETED:
        return session  # ya está cerrada: confirmar de nuevo no hace nada
    if session.post.starts_at > timezone.now():
        raise DomainError('TOO_EARLY', 'Podrás confirmar cuando empiece la tutoría.')
    record_confirmation(session, me)
    return session


def record_confirmation(session: TutoringSession, me: SessionParticipant) -> None:
    """Anota que `me` confirmó. Con el tutor y un aprendiz confirmados, la tutoría queda COMPLETED.

    Quien llama ya bloqueó la tutoría, revisó que empezó y que sigue programada.
    También lo usa la asistencia: decir que la otra parte asistió es confirmar que la tutoría se hizo.
    """
    if me.confirmed_at is None:
        me.confirmed_at = timezone.now()
        me.save(update_fields=['confirmed_at'])
    confirmed = session.participants.filter(confirmed_at__isnull=False)
    if (confirmed.filter(role=SessionParticipant.Role.TUTOR).exists()
            and confirmed.filter(role=SessionParticipant.Role.LEARNER).exists()):
        session.status = TutoringSession.Status.COMPLETED
        session.completed_at = timezone.now()
        session.completion = TutoringSession.Completion.CONFIRMED
        session.save(update_fields=['status', 'completed_at', 'completion'])
        invalidate_public()
