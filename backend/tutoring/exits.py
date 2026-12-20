"""Qué pasa con las tutorías de una cuenta que sale de la plataforma (issue #93, puntos 1 y 3).

Dos casos, con la misma regla de fondo:

- Cuenta desactivada desde /admin (`cancel_for_deactivation`): se cancelan TODAS sus tutorías futuras
  programadas, como tutor o como aprendiz. Además se retiran sus publicaciones abiertas, para que nadie
  más se postule a una publicación de una cuenta inactiva, y se declinan las solicitudes directas que le
  pidieron algo (no puede responderlas).
- Tutor rechazado en la validación (`cancel_for_rejection`): se cancelan las tutorías futuras en las que es
  tutor. Sus ofertas no se borran: siguen ocultas como hasta ahora y vuelven si lo aprueban otra vez.
  Sus tutorías como aprendiz no cambian.

En los dos casos los pagos de las tutorías canceladas quedan «por reembolsar» (lo deja payments al escuchar
la señal `sessions_cancelled`) y la otra parte recibe aviso (notifications). Nada se devuelve solo: lo decide
el administrador en el panel de reembolsos. Las tutorías que ya empezaron no se tocan.

Quien llama debe estar dentro de una transacción y ya bloqueó la cuenta si lo necesita.
"""
from django.db import transaction
from django.utils import timezone

from accounts.models import Account

from . import signals
from .models import Post, PostResponse, SessionParticipant, TutoringSession

DEACTIVATED = 'DEACTIVATED'
TUTOR_REJECTED = 'TUTOR_REJECTED'


def _future_session_ids(account: Account, *, as_tutor_only: bool, now) -> list[int]:
    roles = SessionParticipant.objects.filter(account=account)
    if as_tutor_only:
        roles = roles.filter(role=SessionParticipant.Role.TUTOR)
    return list(TutoringSession.objects.filter(
        status=TutoringSession.Status.SCHEDULED, post__starts_at__gt=now,
        pk__in=roles.values('session_id'),
    ).order_by('pk').values_list('pk', flat=True))


def _cancel(account: Account, *, as_tutor_only: bool, exit_kind: str, now) -> dict:
    session_ids = _future_session_ids(account, as_tutor_only=as_tutor_only, now=now)
    if session_ids:
        # Orden global de bloqueos (como en tutoring.services): primero las publicaciones, después las tutorías.
        # `list(...)` evalúa la consulta: así se toman los bloqueos (un queryset sin evaluar no bloquea nada).
        list(Post.objects.select_for_update().filter(
            pk__in=TutoringSession.objects.filter(pk__in=session_ids).values('post_id')).order_by('pk'))
        list(TutoringSession.objects.select_for_update().filter(pk__in=session_ids).order_by('pk'))
        TutoringSession.objects.filter(pk__in=session_ids, status=TutoringSession.Status.SCHEDULED).update(
            status=TutoringSession.Status.CANCELLED, cancelled_at=now, cancelled_by=None)
        signals.sessions_cancelled.send(sender=TutoringSession, session_ids=session_ids, actor_id=None,
                                        exit_account_id=account.pk, exit_kind=exit_kind)

    # Solicitudes directas que esperaban su respuesta: ya no puede aceptarlas, así que se declinan y el aviso
    # le llega a quien pidió la tutoría.
    declined = list(Post.objects.select_for_update().filter(
        target_tutor=account, status=Post.Status.OPEN, starts_at__gt=now).order_by('pk'))
    for post in declined:
        post.status = Post.Status.DECLINED
        post.save(update_fields=['status'])
        PostResponse.objects.create(post=post, responder=account, status=PostResponse.Status.REJECTED, responded_at=now)
        signals.direct_request_answered.send(sender=Post, post_id=post.pk, accepted=False)
    return {'session_ids': session_ids, 'requests_declined': len(declined)}


@transaction.atomic
def cancel_for_deactivation(account: Account) -> dict:
    """Cuenta desactivada: cancela sus tutorías futuras y retira sus publicaciones abiertas.

    Devuelve {'session_ids', 'requests_declined', 'posts_cancelled'}.
    """
    now = timezone.now()
    result = _cancel(account, as_tutor_only=False, exit_kind=DEACTIVATED, now=now)
    open_posts = list(Post.objects.select_for_update().filter(
        author=account, status__in=[Post.Status.OPEN, Post.Status.FULL], starts_at__gt=now).order_by('pk'))
    posts_cancelled = 0
    for post in open_posts:
        post.status = Post.Status.CANCELLED
        post.cancelled_at = now
        post.save(update_fields=['status', 'cancelled_at'])
        posts_cancelled += 1
    return {**result, 'posts_cancelled': posts_cancelled}


@transaction.atomic
def cancel_for_rejection(account: Account) -> dict:
    """Tutor rechazado: cancela las tutorías futuras en las que enseña. Devuelve {'session_ids', 'requests_declined'}."""
    return _cancel(account, as_tutor_only=True, exit_kind=TUTOR_REJECTED, now=timezone.now())
