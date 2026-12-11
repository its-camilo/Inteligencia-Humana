"""Entregar un cupo y lista de espera.

Respetan las mismas reglas que `services`: transacción, bloqueo de cuentas en orden y revisión
de cruces de horario (BR-10) antes de agendar a alguien.
"""
from django.db import transaction
from django.utils import timezone
from rest_framework import status

from accounts.models import Account
from config.cache import invalidates_public
from config.errors import DomainError

from . import services, signals
from .models import Post, PostResponse, SessionParticipant, TutoringSession, WaitlistEntry


# ---------- Entregar un cupo y lista de espera ----------

# Estados de postulación que ocupan un cupo de una oferta: solo los confirmados.
SEAT_STATUSES = [PostResponse.Status.ACCEPTED]


def _scheduled_learner_session(post: Post, actor: Account) -> TutoringSession | None:
    return post.sessions.filter(status=TutoringSession.Status.SCHEDULED, participants__account=actor,
                                participants__role=SessionParticipant.Role.LEARNER).first()


@invalidates_public
@transaction.atomic
def leave_offer(actor: Account, post_id: int) -> None:
    """Entrego mi cupo de una oferta.

    La postulación (ACCEPTED) y la tutoría programada con su participante se revisan
    por separado. Los datos viejos pueden tener una sin la otra: tutoría cancelada, participante borrado o
    tutoría que nunca se creó. Eso no impide entregar el cupo: la postulación se cierra igual, y el primero
    de la lista de espera pasa a tener el cupo. Solo es NOT_ENROLLED si no hay ni postulación ni tutoría.
    No hay devolución automática: los pagos quedan por reembolsar para que el administrador los revise.
    """
    post = Post.objects.select_for_update().get(pk=post_id)
    responses = list(post.responses.select_for_update().filter(responder=actor, status__in=SEAT_STATUSES))
    session = _scheduled_learner_session(post, actor) if post.type == Post.Type.OFFER else None
    if post.type != Post.Type.OFFER or (not responses and session is None):
        raise DomainError('NOT_ENROLLED', 'No tienes un cupo en esta clase.')
    if post.starts_at <= timezone.now():
        raise DomainError('STATE', 'La clase ya empezó. Si no puedes asistir, cancela la tutoría.')
    services.assert_cancel_window(post)

    now = timezone.now()
    for response in responses:
        # Retirada (no RELEASED): así un pago que llegue después no vuelve a confirmar el cupo que se entregó.
        response.status = PostResponse.Status.WITHDRAWN
        response.responded_at = now
        response.save(update_fields=['status', 'responded_at'])
    post.waitlist.filter(account=actor, status=WaitlistEntry.Status.PROMOTED).update(
        status=WaitlistEntry.Status.LEFT, resolved_at=now)

    if session is not None:
        session.participants.filter(account=actor).delete()
        if session.participants.filter(role=SessionParticipant.Role.LEARNER).exists():
            signals.learner_left.send(sender=TutoringSession, session_id=session.pk, account_id=actor.pk)
        else:
            session.status = TutoringSession.Status.CANCELLED  # sin aprendices no queda tutoría que agendar
            session.cancelled_at = now
            session.cancelled_by = actor
            session.save(update_fields=['status', 'cancelled_at', 'cancelled_by'])
            signals.sessions_cancelled.send(sender=TutoringSession, session_ids=[session.pk], actor_id=actor.pk)
    signals.seat_given_up.send(sender=PostResponse, account_id=actor.pk,
                               response_ids=[r.pk for r in responses],
                               session_id=session.pk if session is not None else None)

    # Solo una clase llena vuelve a abrir. Una retirada se queda retirada aunque alguien entregue su cupo.
    if post.status == Post.Status.FULL and services.seats_taken(post) < post.capacity:
        post.status = Post.Status.OPEN
        post.save(update_fields=['status'])
    promote_waitlist(post)


def _seats_left(post: Post) -> int:
    return post.capacity - services.seats_taken(post)


def promote_waitlist(post: Post) -> list[WaitlistEntry]:
    """Le da el cupo libre al primero de la fila que pueda asistir. Quien tenga un cruce se omite.

    Solo las clases gratuitas promueven a alguien. En una clase con precio el cupo no se aparta: quien
    quiera entrar paga directamente, y el cupo se confirma al aprobarse el pago.
    """
    promoted = []
    # Una clase retirada, vencida o rechazada no vuelve a agendar a nadie, aunque quede un cupo libre.
    if post.status not in (Post.Status.OPEN, Post.Status.FULL):
        return promoted
    if post.type != Post.Type.OFFER or post.starts_at <= timezone.now() or post.price > 0:
        return promoted
    for entry in post.waitlist.filter(status=WaitlistEntry.Status.WAITING).select_related('account'):
        if _seats_left(post) <= 0:
            break
        try:
            services.lock_accounts(entry.account, post.author)
            services.assert_free(entry.account, post.starts_at, post.ends_at, 'Tú')
            services.assert_free(post.author, post.starts_at, post.ends_at, 'El tutor', exclude_post=post)
            services.enroll_learner(post, entry.account)
        except DomainError:
            entry.status = WaitlistEntry.Status.SKIPPED
        else:
            signals.waitlist_promoted.send(sender=WaitlistEntry, post_id=post.pk, account_id=entry.account_id)
            entry.status = WaitlistEntry.Status.PROMOTED
            promoted.append(entry)
        entry.resolved_at = timezone.now()
        entry.save(update_fields=['status', 'resolved_at'])
    return promoted


@transaction.atomic
def join_waitlist(actor: Account, post_id: int) -> WaitlistEntry:
    post = Post.objects.select_for_update().get(pk=post_id)
    if post.type != Post.Type.OFFER or post.target_tutor_id:
        raise DomainError('NOT_OFFER', 'La lista de espera es solo para clases con cupo.')
    if post.author_id == actor.pk:
        raise DomainError('OWN_POST', 'Es tu publicación.')
    if post.status not in (Post.Status.OPEN, Post.Status.FULL):
        raise DomainError('CLOSED', 'Esta clase ya no recibe personas.')
    services.assert_apply_open(post)
    if services.seats_taken(post) < post.capacity:
        raise DomainError('HAS_SEATS', 'Todavía hay cupo: tómalo directamente.')
    if post.responses.filter(responder=actor, status=PostResponse.Status.ACCEPTED).exists():
        raise DomainError('DUPLICATE', 'Ya tienes un cupo en esta clase.')
    if post.waitlist.filter(account=actor, status=WaitlistEntry.Status.WAITING).exists():
        raise DomainError('DUPLICATE', 'Ya estás en la lista de espera.')
    return WaitlistEntry.objects.create(post=post, account=actor)


@transaction.atomic
def leave_waitlist(actor: Account, post_id: int) -> None:
    entry = WaitlistEntry.objects.select_for_update().filter(
        post_id=post_id, account=actor, status=WaitlistEntry.Status.WAITING).first()
    if entry is None:
        raise DomainError('NOT_WAITING', 'No estás en la lista de espera de esta clase.')
    entry.status = WaitlistEntry.Status.LEFT
    entry.resolved_at = timezone.now()
    entry.save(update_fields=['status', 'resolved_at'])
