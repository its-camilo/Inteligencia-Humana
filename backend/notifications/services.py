"""Cola de correos: qué se encola, cuándo vence cada uno, y el envío con reintentos.

Idempotencia: una fila por (tutoría, tipo, persona, horario) (ver el modelo). Encolar dos veces lo mismo
—por reintento de una petición, por el barrido del comando o por señales repetidas— no crea otro correo.
"""
import logging
from dataclasses import dataclass, field
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.db.models import F, Q
from django.utils import timezone

from tutoring.models import SessionParticipant, TutoringSession

from . import gmail, inbox, messages
from .models import Notification

log = logging.getLogger(__name__)
K = Notification.Kind
S = Notification.Status

REMINDER_LEAD = {K.REMINDER_24H: timedelta(hours=24), K.REMINDER_1H: timedelta(hours=1)}
# Cuánto después de su hora un recordatorio sigue valiendo (si el programador de tareas estuvo caído).
REMINDER_MAX_LATE = {K.REMINDER_24H: timedelta(hours=6), K.REMINDER_1H: timedelta(minutes=30)}
# Tutorías agendadas antes de que existiera la cola: se les ponen recordatorios si su hora cae dentro de este margen.
BACKFILL_HORIZON = timedelta(hours=25)
BACKFILL_GRACE = timedelta(hours=2)
MAX_ATTEMPTS = 6
RETRY_DELAYS = [timedelta(minutes=5), timedelta(minutes=15), timedelta(hours=1), timedelta(hours=3), timedelta(hours=6)]
CLAIM_TIMEOUT = timedelta(minutes=15)  # un envío "en curso" más viejo que esto se da por perdido y se reintenta
DEMO_EMAIL_PREFIX = 'demo.'  # mismo criterio que frontend/src/domain/calendar.ts


def is_demo(email: str) -> bool:
    return email.lower().startswith(DEMO_EMAIL_PREFIX)


# ---------- Encolar ----------

def _enqueue(session: TutoringSession, kind: str, accounts, *, send_at, payload=None, starts_at=None) -> list[Notification]:
    created = []
    starts_at = starts_at or session.post.starts_at
    for account in accounts:
        if not account.email or is_demo(account.email):
            continue
        try:
            with transaction.atomic():
                row, new = Notification.objects.get_or_create(
                    session=session, kind=kind, recipient=account, starts_at=starts_at,
                    defaults={'to_email': account.email, 'send_at': send_at, 'payload': payload or {}})
        except IntegrityError:  # otra transacción la encoló al mismo tiempo
            continue
        if new:
            created.append(row)
        elif row.status == S.SKIPPED and kind in REMINDER_LEAD and send_at > timezone.now():
            # Volvió a un horario que ya había tenido: el recordatorio descartado vuelve a valer.
            Notification.objects.filter(pk=row.pk).update(status=S.PENDING, last_error='', send_at=send_at)
    return created


def schedule_reminders(session: TutoringSession, accounts, now, grace=timedelta(0)) -> None:
    start = session.post.starts_at
    if start <= now:
        return
    for kind, lead in REMINDER_LEAD.items():
        due = start - lead
        if due >= now - grace:  # un recordatorio cuya hora ya pasó (tutoría agendada con poco tiempo) no se manda
            _enqueue(session, kind, accounts, send_at=due)
    # Menos de 1 h para el inicio y el recordatorio de 1 h ya venció: enviar de inmediato (sin duplicar más tarde).
    if now < start and start - now <= timedelta(hours=1):
        _enqueue(session, K.REMINDER_1H, accounts, send_at=now)


def notify_scheduled(session_id: int, account_ids: list[int], now=None) -> None:
    """Confirmación al agendar, más los recordatorios de 24 h y 1 h para esas personas."""
    now = now or timezone.now()
    session = TutoringSession.objects.select_related('post').filter(pk=session_id).first()
    if session is None or session.status != TutoringSession.Status.SCHEDULED:
        return
    accounts = [p.account for p in session.participants.select_related('account') if p.account_id in account_ids]
    _enqueue(session, K.CONFIRMATION, accounts, send_at=now)
    schedule_reminders(session, accounts, now)
    for account in accounts:
        inbox.send_due_reminders(now=now, account=account)


def notify_cancelled(session_id: int, account_ids: list[int] | None = None, now=None) -> None:
    """Aviso de cancelación a todos los participantes (o solo a `account_ids`, p. ej. quien entregó su cupo)."""
    now = now or timezone.now()
    session = TutoringSession.objects.select_related('post').filter(pk=session_id).first()
    if session is None:
        return
    if account_ids is None:
        accounts = [p.account for p in session.participants.select_related('account')]
    else:
        from accounts.models import Account
        accounts = list(Account.objects.filter(pk__in=account_ids))
    _enqueue(session, K.CANCELLED, accounts, send_at=now)


def notify_seat_left(session_id: int, learner_id: int, now=None) -> None:
    """Entregar un cupo: quien entregó recibe que su cupo quedó entregado; el tutor, que la tutoría sigue.

    Dos filas por separado (payload `for`), así cada una lleva su texto y la clave de idempotencia no choca.
    """
    now = now or timezone.now()
    session = TutoringSession.objects.select_related('post').filter(pk=session_id).first()
    if session is None:
        return
    from accounts.models import Account
    leaver = list(Account.objects.filter(pk=learner_id))
    tutors = list(Account.objects.filter(pk__in=session.participants.filter(
        role=SessionParticipant.Role.TUTOR).values_list('account_id', flat=True)))
    _enqueue(session, K.SEAT_LEFT, leaver, send_at=now, payload={'for': 'learner'})
    _enqueue(session, K.SEAT_LEFT, tutors, send_at=now, payload={'for': 'tutor'})


def backfill_reminders(now=None) -> int:
    """Recordatorios para tutorías que ya estaban agendadas antes de la cola. Devuelve cuántas filas creó."""
    now = now or timezone.now()
    sessions = list(TutoringSession.objects.filter(
        status=TutoringSession.Status.SCHEDULED, post__starts_at__gt=now, post__starts_at__lte=now + BACKFILL_HORIZON,
    ).select_related('post').prefetch_related('participants__account'))
    covered = set(Notification.objects.filter(session__in=sessions).values_list('session_id', 'recipient_id', 'starts_at'))
    created = 0
    for session in sessions:
        todo = [p.account for p in session.participants.all()
                if (session.pk, p.account_id, session.post.starts_at) not in covered]
        if todo:
            before = Notification.objects.filter(session=session).count()
            schedule_reminders(session, todo, now, grace=BACKFILL_GRACE)
            created += Notification.objects.filter(session=session).count() - before
    return created


# ---------- Enviar ----------

@dataclass
class Report:
    configured: bool = True
    sent: int = 0
    skipped: int = 0
    retry: int = 0
    failed: int = 0
    waiting: int = 0  # vencidos y sin enviar porque no hay credenciales
    auth_error: str = ''
    errors: list[str] = field(default_factory=list)


def _skip_reason(n: Notification, now) -> str:
    """Por qué este correo ya no debe salir ('' si sigue valiendo)."""
    if is_demo(n.to_email):
        return 'Cuenta de demostración.'
    if n.kind in (K.CANCELLED, K.SEAT_LEFT):  # avisos de algo que ya pasó: no dependen de seguir inscrito
        return ''
    session, post = n.session, n.session.post
    if session.status != TutoringSession.Status.SCHEDULED:
        return 'La tutoría ya no está programada.'
    if post.starts_at != n.starts_at:
        return 'El horario cambió.'
    if not session.participants.filter(account_id=n.recipient_id).exists():
        return 'La persona ya no participa.'
    if n.kind in REMINDER_LEAD and now > n.send_at + REMINDER_MAX_LATE[n.kind]:
        return 'Llegó tarde para ser útil.'
    if now >= post.ends_at:
        return 'La tutoría ya terminó.'
    return ''


def _claim(pk: int, now) -> bool:
    """Reserva la fila para este proceso. Si dos comandos corren a la vez, solo uno la obtiene."""
    stale = now - CLAIM_TIMEOUT
    return bool(Notification.objects.filter(
        Q(status=S.PENDING) | Q(status=S.SENDING, claimed_at__lt=stale), pk=pk,
    ).update(status=S.SENDING, claimed_at=now, attempts=F('attempts') + 1))


def deliver_due(now=None, limit=200, sender=None) -> Report:
    """Envía lo que ya venció. Sin credenciales de Gmail no envía nada y no falla: los correos siguen en cola."""
    now = now or timezone.now()
    report = Report()
    due = Notification.objects.filter(send_at__lte=now).filter(
        Q(status=S.PENDING, next_attempt_at__isnull=True) | Q(status=S.PENDING, next_attempt_at__lte=now)
        | Q(status=S.SENDING, claimed_at__lt=now - CLAIM_TIMEOUT))
    if not gmail.is_configured():
        report.configured, report.waiting = False, due.count()
        return report
    sender = sender or gmail.GmailSender()
    for pk in list(due.order_by('send_at', 'id').values_list('pk', flat=True)[:limit]):
        if not _claim(pk, now):
            continue
        n = Notification.objects.select_related('session__post__subject', 'recipient').get(pk=pk)
        reason = _skip_reason(n, now)
        if reason:
            Notification.objects.filter(pk=pk).update(status=S.SKIPPED, last_error=reason)
            report.skipped += 1
            continue
        if n.attempts > MAX_ATTEMPTS:  # se reclamó demasiadas veces sin terminar (el proceso se cayó cada vez)
            Notification.objects.filter(pk=pk).update(status=S.FAILED, last_error='Demasiados intentos.')
            report.failed += 1
            continue
        try:
            try:
                subject, body, html_body = messages.render(n)
            except Exception as e:  # noqa: BLE001  un correo con datos raros no debe frenar a los demás
                log.exception('notifications: no se pudo armar el correo %s', pk)
                raise gmail.GmailError(f'No se pudo armar el correo: {type(e).__name__}', retryable=False)
            message_id = sender.send(n.to_email, subject, body, html_body=html_body)
        except gmail.GmailAuthError as e:
            # Configuración, no el correo: se devuelve a la cola sin gastar el intento y se corta la corrida.
            Notification.objects.filter(pk=pk).update(status=S.PENDING, attempts=F('attempts') - 1, claimed_at=None)
            report.auth_error = str(e)[:200]
            break
        except gmail.GmailError as e:
            _record_failure(n, str(e), e.retryable, now, report)
            continue
        Notification.objects.filter(pk=pk).update(status=S.SENT, sent_at=timezone.now(), provider_message_id=message_id,
                                                  last_error='', claimed_at=None)
        report.sent += 1
    return report


def _record_failure(n: Notification, error: str, retryable: bool, now, report: Report) -> None:
    error = error[:200]
    report.errors.append(f'{n.pk}: {error}')
    if not retryable or n.attempts >= MAX_ATTEMPTS:
        Notification.objects.filter(pk=n.pk).update(status=S.FAILED, last_error=error, claimed_at=None)
        report.failed += 1
        return
    delay = RETRY_DELAYS[min(n.attempts, len(RETRY_DELAYS)) - 1]
    Notification.objects.filter(pk=n.pk).update(status=S.PENDING, last_error=error, claimed_at=None,
                                                next_attempt_at=now + delay)
    report.retry += 1
