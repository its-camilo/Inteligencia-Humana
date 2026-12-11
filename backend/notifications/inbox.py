"""Avisos dentro de la app: se crean al ocurrir el hecho y se leen desde el centro de notificaciones.

Los textos no incluyen correo ni teléfono de nadie (Ley 1581): solo el nombre de pila y datos de la tutoría.
"""
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone

from accounts.models import Account
from tutoring.models import Post, PostResponse, SessionParticipant, TutoringSession

from .messages import when
from .models import InAppNotification

K = InAppNotification.Kind
KEEP_LAST = 50  # lo que devuelve la lista
# Un recordatorio vale mientras su momento no haya pasado demasiado (si el temporizador estuvo caído).
REMINDER_24H_WINDOW = timedelta(hours=6)
SESSIONS_LINK = '/mis-tutorias'


def _first(account: Account) -> str:
    return account.full_name.split()[0] if account.full_name.split() else 'Alguien'


def push(recipient_id: int, kind: str, title: str, body: str = '', link: str = '', *, key: str) -> InAppNotification | None:
    """Crea el aviso si no existe uno con la misma `key` para esa persona."""
    try:
        with transaction.atomic():
            row, new = InAppNotification.objects.get_or_create(
                recipient_id=recipient_id, dedupe_key=key[:80],
                defaults={'kind': kind, 'title': title[:120], 'body': body[:300], 'link': link})
    except IntegrityError:  # otra transacción lo creó al mismo tiempo
        return None
    return row if new else None


# ---------- Hechos de solicitudes y postulaciones ----------

def on_direct_request(post_id: int) -> None:
    post = Post.objects.select_related('author', 'subject').get(pk=post_id)
    push(post.target_tutor_id, K.REQUEST_RECEIVED, f'{_first(post.author)} te pidió una tutoría',
         f'{post.subject.name} · {when(post.starts_at)}', f'/publicaciones/{post.pk}', key=f'req:{post.pk}')


def on_post_responded(post_id: int, response_id: int) -> None:
    response = PostResponse.objects.select_related('responder', 'post__subject').get(pk=response_id)
    post, who = response.post, _first(response.responder)
    if post.type == Post.Type.REQUEST:
        push(post.author_id, K.APPLICATION_RECEIVED, f'{who} se postuló a tu solicitud',
             f'{post.title} · elige a quien te ayude', f'/publicaciones/{post.pk}', key=f'app:{response.pk}')
    else:
        push(post.author_id, K.SEAT_TAKEN, f'{who} tomó un cupo en tu clase',
             f'{post.title} · {when(post.starts_at)}', SESSIONS_LINK, key=f'seat:{response.pk}')


def on_direct_request_answered(post_id: int, accepted: bool) -> None:
    post = Post.objects.select_related('target_tutor', 'subject').get(pk=post_id)
    who = _first(post.target_tutor)
    if accepted:
        push(post.author_id, K.REQUEST_ACCEPTED, f'{who} aceptó tu solicitud',
             f'{post.title} · {when(post.starts_at)}', SESSIONS_LINK, key=f'req-ok:{post.pk}')
    else:
        push(post.author_id, K.REQUEST_DECLINED, f'{who} no pudo aceptar tu solicitud',
             f'{post.title}. Puedes pedirle a otro tutor.', '/tutores', key=f'req-no:{post.pk}')


def on_application_chosen(post_id: int, accepted_response_id: int, rejected_response_ids: list[int]) -> None:
    post = Post.objects.select_related('author').get(pk=post_id)
    chosen = PostResponse.objects.get(pk=accepted_response_id)
    push(chosen.responder_id, K.APPLICATION_ACCEPTED, f'{_first(post.author)} aceptó tu postulación',
         f'{post.title} · {when(post.starts_at)}', SESSIONS_LINK, key=f'app-ok:{chosen.pk}')
    for response in PostResponse.objects.filter(pk__in=rejected_response_ids):
        push(response.responder_id, K.APPLICATION_NOT_CHOSEN, 'Tu postulación no fue elegida',
             f'{post.title}. Hay más solicitudes en la cartelera.', '/cartelera', key=f'app-no:{response.pk}')


def on_waitlist_promoted(post_id: int, account_id: int) -> None:
    post = Post.objects.get(pk=post_id)
    push(account_id, K.WAITLIST_PROMOTED, 'Se liberó un cupo y es tuyo',
         f'{post.title} · {when(post.starts_at)}', SESSIONS_LINK, key=f'wait:{post.pk}:{post.starts_at.isoformat()}')


# ---------- Hechos de tutorías ----------

def _session(session_id: int) -> TutoringSession:
    return TutoringSession.objects.select_related('post').get(pk=session_id)


def on_sessions_cancelled(session_ids: list[int], actor_id: int | None = None) -> None:
    """Avisa a los participantes, salvo a quien canceló (ya lo sabe)."""
    for session in TutoringSession.objects.filter(pk__in=session_ids).select_related('post'):
        actor = Account.objects.filter(pk=actor_id).first() if actor_id else None
        who = f'{_first(actor)} canceló' if actor else 'Se canceló'
        for p in session.participants.exclude(account_id=actor_id):
            push(p.account_id, K.SESSION_CANCELLED, f'{who} la tutoría', f'{session.post.title} · {when(session.post.starts_at)}',
                 SESSIONS_LINK, key=f'cancel:{session.pk}')


def on_learner_left(session_id: int, account_id: int) -> None:
    session = _session(session_id)
    leaver = Account.objects.get(pk=account_id)
    for p in session.participants.filter(role=SessionParticipant.Role.TUTOR):
        push(p.account_id, K.LEARNER_LEFT, f'{_first(leaver)} entregó su cupo',
             f'{session.post.title} · {when(session.post.starts_at)}', SESSIONS_LINK,
             key=f'left:{session.pk}:{account_id}:{session.post.starts_at.isoformat()}')


def on_session_rescheduled(session_id: int) -> None:
    session = _session(session_id)
    start = session.post.starts_at
    for p in session.participants.all():
        push(p.account_id, K.SESSION_RESCHEDULED, 'Tu tutoría tiene nuevo horario',
             f'{session.post.title} · {when(start, session.post.ends_at)}', SESSIONS_LINK,
             key=f'resched:{session.pk}:{start.isoformat()}')


# ---------- Recordatorios ----------

def send_due_reminders(now=None, account: Account | None = None) -> int:
    """Crea los recordatorios de 24 h y 1 h que ya valen. Idempotente. Devuelve cuántos creó.

    Lo corre `send_due_notifications` (temporizador) y, para esa persona, la lista de avisos al abrirse.
    """
    now = now or timezone.now()
    sessions = TutoringSession.objects.filter(
        status=TutoringSession.Status.SCHEDULED, post__starts_at__gt=now,
        post__starts_at__lte=now + timedelta(hours=24)).select_related('post')
    if account is not None:
        sessions = sessions.filter(participants__account=account)
    created = 0
    for session in sessions.prefetch_related('participants'):
        start = session.post.starts_at
        # 24 h: ventana estrecha alrededor de «falta un día»; quien se une después no recibe un recordatorio tardío.
        kinds = []
        until = start - now
        if timedelta(hours=22) < until <= timedelta(hours=24):
            kinds.append((K.REMINDER_24H, 'Tu tutoría es mañana'))
        if start - now <= timedelta(hours=1):
            kinds.append((K.REMINDER_1H, 'Tu tutoría empieza en menos de una hora'))
        for kind, title in kinds:
            for p in session.participants.all():
                if account is not None and p.account_id != account.pk:
                    continue
                if push(p.account_id, kind, title, f'{session.post.title} · {when(start, session.post.ends_at)}',
                        SESSIONS_LINK, key=f'{kind}:{session.pk}:{start.isoformat()}'):
                    created += 1
    return created
