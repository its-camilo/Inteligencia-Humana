"""Reglas de negocio de las tutorías (capa de servicios).

Las vistas solo traducen HTTP y llaman a estas funciones; aquí no hay nada de HTTP.
Las reglas BR-xx vienen del Workshop 2 y son las mismas que valida el front en
frontend/src/domain/rules.ts (el front avisa rápido, el backend garantiza).

Un cupo con precio no se aparta mientras la persona paga. Solo se confirma cuando Wompi aprueba el pago
(`confirm_paid_seat`), revisando cupo y horario en ese momento.
"""
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from rest_framework import status

from accounts.availability import covers_any
from django.db.models import Q

from accounts.models import Account, TutorProfile
from config.cache import invalidates_public
from config.errors import DomainError

from . import lifecycle, signals
from .limits import (
    APPLY_DEADLINE_MINUTES, CANCEL_DEADLINE_MINUTES, CAPACITY_MAX, check_publish_limits,
)
from .models import Post, PostResponse, SessionParticipant, TutoringSession, WaitlistEntry

MAX_OFFER_CAPACITY = CAPACITY_MAX
APPLY_DEADLINE = timedelta(minutes=APPLY_DEADLINE_MINUTES)
CANCEL_DEADLINE = timedelta(minutes=CANCEL_DEADLINE_MINUTES)
# Ofertas de un tutor al que la administración rechazó. Salen de cartelera y búsquedas; si lo aprueban de nuevo, vuelven.
REJECTED_TUTOR_OFFER = Q(type=Post.Type.OFFER, author__tutor_profile__approval_status=TutorProfile.Approval.REJECTED)


def on_board(qs):
    """Quita de una consulta de publicaciones las ofertas de tutores rechazados (cartelera, búsquedas, favoritos)."""
    return qs.exclude(REJECTED_TUTOR_OFFER)


def offer_author_rejected(post: Post) -> bool:
    return (post.type == Post.Type.OFFER and TutorProfile.objects.filter(
        account_id=post.author_id, approval_status=TutorProfile.Approval.REJECTED).exists())
PENDING = PostResponse.Status.PENDING
ACCEPTED = PostResponse.Status.ACCEPTED


def expire_old_posts() -> None:
    Post.objects.filter(status=Post.Status.OPEN, starts_at__lt=timezone.now()).update(status=Post.Status.EXPIRED)


def assert_apply_open(post: Post) -> None:
    """No se aceptan postulaciones ni cupos en los últimos 30 minutos antes del inicio."""
    now = timezone.now()
    if post.starts_at <= now:
        raise DomainError('CLOSED', 'Esta publicación ya no recibe respuestas.')
    assert_apply_window(post)


def assert_apply_window(post: Post) -> None:
    """Solo el margen de 30 minutos (la publicación ya debe ser futura)."""
    if post.starts_at - timezone.now() < APPLY_DEADLINE:
        raise DomainError(
            'APPLY_CLOSED',
            'Ya no se aceptan postulaciones ni cupos con menos de 30 minutos para el inicio.',
            status.HTTP_409_CONFLICT,
        )


def assert_cancel_window(post: Post) -> None:
    """Solo el margen de 15 minutos (la publicación ya debe ser futura)."""
    if post.starts_at - timezone.now() < CANCEL_DEADLINE:
        raise DomainError(
            'CANCEL_CLOSED',
            'Ya no se pueden cancelar ni entregar cupos con menos de 15 minutos para el inicio.',
            status.HTTP_409_CONFLICT,
        )


def validate_post(data: dict) -> None:
    """BR-03 (datos completos), BR-04 (lugar si es presencial), BR-05 (precio total entero)."""
    if data['ends_at'] <= data['starts_at']:
        raise DomainError('INVALID', 'La hora de fin debe ser posterior a la de inicio.')
    if data['starts_at'] <= timezone.now():
        raise DomainError('INVALID', 'La sesión debe ser en el futuro.')
    if data['modality'] == Post.Modality.IN_PERSON and not data.get('place', '').strip():
        raise DomainError('INVALID', 'Si es presencial, indica el lugar (edificio, salón o sitio).')
    if data['type'] == Post.Type.REQUEST and data.get('capacity', 1) != 1:
        raise DomainError('INVALID', 'Una solicitud es para una persona.')
    if data['type'] == Post.Type.OFFER and not 1 <= data.get('capacity', 1) <= MAX_OFFER_CAPACITY:
        raise DomainError('INVALID', f'El cupo va de 1 a {MAX_OFFER_CAPACITY} personas.')


@invalidates_public
def create_post(author: Account, data: dict) -> Post:
    validate_post(data)
    check_publish_limits(data['price'], data.get('capacity', 1))
    if data['type'] == Post.Type.OFFER and not author.is_active_tutor:
        raise DomainError('NOT_TUTOR', 'Activa tu perfil de tutor para publicar ofertas.')
    if data['modality'] == Post.Modality.VIRTUAL:
        data['place'] = ''
    return Post.objects.create(author=author, **data)


@invalidates_public
@transaction.atomic
def create_direct_request(author: Account, tutor: Account, data: dict) -> Post:
    """HU-08: pedirle la tutoría a un tutor concreto, dentro de su disponibilidad."""
    data = {**data, 'type': Post.Type.REQUEST, 'capacity': 1}
    validate_post(data)
    check_publish_limits(data['price'], 1)
    if data['starts_at'] - timezone.now() < APPLY_DEADLINE:
        raise DomainError(
            'APPLY_CLOSED',
            'Ya no se pueden pedir tutorías con menos de 30 minutos para el inicio.',
            status.HTTP_409_CONFLICT,
        )
    if tutor.pk == author.pk:
        raise DomainError('OWN_PROFILE', 'No puedes pedirte una tutoría a ti mismo.')
    profile = tutor.tutor_profile
    if not profile.subjects.filter(pk=data['subject'].pk).exists():
        raise DomainError('SUBJECT', f'{tutor.full_name} no enseña esa materia.')
    fits = covers_any(profile.availability.all(), data['starts_at'], data['ends_at'])
    if not fits:
        raise DomainError('OUT_OF_AVAILABILITY', 'El horario debe estar dentro de una franja disponible del tutor.')
    lock_accounts(author)
    assert_free(author, data['starts_at'], data['ends_at'], 'Tú')
    if data['modality'] == Post.Modality.VIRTUAL:
        data['place'] = ''
    post = Post.objects.create(author=author, target_tutor=tutor, **data)
    signals.direct_request_created.send(sender=Post, post_id=post.pk)
    return post


def lock_accounts(*accounts: Account) -> None:
    """Bloqueo pesimista de las cuentas que una operación va a revisar o agendar.

    `assert_free` lee las tutorías de cada cuenta. Sin bloqueo, dos aceptaciones simultáneas
    en publicaciones distintas podrían leer ambas "libre" y agendar un cruce (BR-10).
    Debe llamarse dentro de una transacción, después de bloquear la Post y antes de
    `assert_free`.

    Orden global: Post primero y luego cuentas por id ascendente. Cada fila se bloquea con
    su propia consulta, en ese orden, así todas las operaciones adquieren los locks en el
    mismo sentido y no hay deadlock por orden cruzado.
    """
    for pk in sorted({account.pk for account in accounts}):
        Account.objects.select_for_update().get(pk=pk)


def assert_free(account: Account, starts_at, ends_at, who: str, exclude_post: Post | None = None) -> None:
    """BR-10: nadie puede tener dos tutorías programadas que se crucen."""
    busy = SessionParticipant.objects.filter(
        account=account,
        session__status=TutoringSession.Status.SCHEDULED,
        session__post__starts_at__lt=ends_at,
        session__post__ends_at__gt=starts_at,
    )
    if exclude_post is not None:
        busy = busy.exclude(session__post=exclude_post)
    if busy.exists():
        raise DomainError('SCHEDULE_CONFLICT',
                          f'{who} ya tiene una tutoría programada que se cruza con este horario.',
                          status.HTTP_409_CONFLICT)


def _scheduled_session(post: Post) -> TutoringSession:
    session = post.sessions.filter(status=TutoringSession.Status.SCHEDULED).first()
    if session is None:
        session = TutoringSession.objects.create(
            post=post, place_or_link=post.place if post.modality == Post.Modality.IN_PERSON else '')
    return session


def _first_name(account: Account) -> str:
    return account.full_name.split()[0] if account.full_name else account.email


@invalidates_public
@transaction.atomic
def respond(actor: Account, post_id: int, message: str, *, charge: bool = True) -> PostResponse:
    """Postularse a una solicitud abierta o tomar un cupo gratuito de una oferta.

    Una oferta con precio no se toma aquí: la persona paga primero y el cupo se confirma al aprobarse
    el pago (ver `payments.services.create_offer_checkout`). `charge=False` solo lo usa `seed_demo`.
    """
    post = Post.objects.select_for_update().get(pk=post_id)
    if post.author_id == actor.pk:
        raise DomainError('OWN_POST', 'Es tu publicación.')  # BR-08
    if post.status != Post.Status.OPEN or post.target_tutor_id:
        raise DomainError('CLOSED', 'Esta publicación ya no recibe respuestas.')
    assert_apply_open(post)
    if offer_author_rejected(post):
        raise DomainError('CLOSED', 'Esta publicación ya no recibe respuestas.')
    if post.type == Post.Type.REQUEST and not actor.is_active_tutor:
        raise DomainError('NOT_TUTOR', 'Activa tu perfil de tutor para postularte a solicitudes.')  # BR-06
    if post.type == Post.Type.REQUEST and len(message.strip()) < 20:
        raise DomainError('INVALID', 'Cuenta en al menos 20 caracteres por qué puedes ayudar.')
    if post.responses.filter(responder=actor).exclude(status__in=[PostResponse.Status.WITHDRAWN,
                                                                  PostResponse.Status.RELEASED]).exists():
        raise DomainError('DUPLICATE', 'Ya respondiste a esta publicación.')
    # Una oferta agenda al tutor (autor) y al aprendiz al instante; una solicitud solo deja pendiente.
    if post.type == Post.Type.REQUEST:
        lock_accounts(actor)
    else:
        lock_accounts(actor, post.author)
    assert_free(actor, post.starts_at, post.ends_at, 'Tú')

    if post.type == Post.Type.REQUEST:
        # BR-07: postularse es aceptar las condiciones publicadas; queda pendiente.
        response = PostResponse.objects.create(post=post, responder=actor, message=message.strip())
        signals.post_responded.send(sender=PostResponse, post_id=post.pk, response_id=response.pk)
        return response

    # Oferta: el tutor autor también debe estar libre; exclude_post evita chocar con la sesión de esta oferta.
    assert_free(post.author, post.starts_at, post.ends_at, _first_name(post.author), exclude_post=post)
    if seats_taken(post) >= post.capacity:
        raise DomainError('FULL', 'No quedan cupos.', status.HTTP_409_CONFLICT)
    if post.price > 0 and charge:
        raise DomainError('PAYMENT_REQUIRED', 'Esta clase tiene costo. Paga para tomar el cupo.',
                          status.HTTP_409_CONFLICT)
    return enroll_learner(post, actor, message.strip())


# ---------- Cupos y confirmación de pagos ----------

def seats_taken(post: Post) -> int:
    """Cupos ocupados: aprendices ya agendados. Un pago en curso no ocupa cupo."""
    return SessionParticipant.objects.filter(
        session__post=post, session__status=TutoringSession.Status.SCHEDULED,
        role=SessionParticipant.Role.LEARNER).count()


def seat_blocker(post: Post, learner: Account, response: PostResponse | None = None) -> DomainError | None:
    """Por qué no se puede confirmar este cupo ahora, o None si se puede.

    Lo usan el checkout (aviso antes de cobrar) y la confirmación al aprobarse el pago (decisiva).
    Quien llama debe tener bloqueada la publicación. Las cuentas se bloquean en `confirm_paid_seat`.
    Oferta: `response` es None y el cupo lo ocupa la persona que paga.
    Solicitud: `response` es la postulación o aceptación del tutor, y la persona que paga es quien la pidió.
    """
    now = timezone.now()
    if post.status in (Post.Status.CANCELLED, Post.Status.EXPIRED, Post.Status.DECLINED):
        return DomainError('CLOSED', 'Esta publicación ya no recibe respuestas.', status.HTTP_409_CONFLICT)
    try:
        assert_apply_open(post)
    except DomainError as error:
        return error
    if offer_author_rejected(post):
        return DomainError('CLOSED', 'Esta publicación ya no recibe respuestas.', status.HTTP_409_CONFLICT)
    if post.type == Post.Type.OFFER:
        if response is not None:
            return DomainError('STATE', 'Esta oferta no tiene postulaciones que confirmar.', status.HTTP_409_CONFLICT)
        already = (post.responses.filter(responder=learner, status=ACCEPTED).exists()
                   or SessionParticipant.objects.filter(session__post=post, account=learner,
                                                        session__status=TutoringSession.Status.SCHEDULED,
                                                        role=SessionParticipant.Role.LEARNER).exists())
        if already:
            return DomainError('DUPLICATE', 'Ya tienes un cupo en esta clase.', status.HTTP_409_CONFLICT)
        if seats_taken(post) >= post.capacity:
            return DomainError('FULL', 'No quedan cupos.', status.HTTP_409_CONFLICT)
        tutor = post.author
    else:
        if response is None or response.post_id != post.pk or response.status != PENDING or post.status != Post.Status.OPEN:
            return DomainError('STATE', 'Esta postulación ya no se puede confirmar.', status.HTTP_409_CONFLICT)
        if post.responses.filter(status=ACCEPTED).exists():
            return DomainError('STATE', 'Ya se eligió a otra persona para esta solicitud.', status.HTTP_409_CONFLICT)
        tutor = response.responder
    try:
        assert_free(learner, post.starts_at, post.ends_at,
                    'Tú' if learner.pk == post.author_id else _first_name(learner), exclude_post=post)
        assert_free(tutor, post.starts_at, post.ends_at,
                    'Tú' if tutor.pk == post.author_id else _first_name(tutor), exclude_post=post)
    except DomainError as error:
        return error
    return None


def confirm_paid_seat(post_id: int, payer_id: int, response_id: int | None = None):
    """Wompi aprobó el pago de un cupo: lo confirma si todavía se puede.

    Devuelve (postulación, tutoría) cuando el cupo queda confirmado. Devuelve None cuando no se puede
    (cupo lleno, horario cruzado, publicación cerrada o pago que no corresponde). En ese caso el pago
    queda por reembolsar para que lo revise el administrador. Quien llama debe bloquear la publicación antes.
    """
    post = Post.objects.select_for_update().get(pk=post_id)
    learner = Account.objects.get(pk=payer_id)
    response = None
    if response_id is not None:
        response = PostResponse.objects.select_for_update().select_related('responder').get(pk=response_id)
        if response.post_id != post.pk or post.author_id != payer_id:
            return None  # en una solicitud paga quien la pidió
        tutor = response.responder
    else:
        if post.type != Post.Type.OFFER:
            return None
        tutor = post.author
    lock_accounts(learner, tutor)
    if seat_blocker(post, learner, response) is not None:
        return None
    if response is None:
        response = PostResponse.objects.create(post=post, responder=learner, status=PENDING)
    session = _activate(post, response)
    if post.type == Post.Type.OFFER:
        # Quien estaba en la fila y paga, ya tiene su cupo: sale de la fila.
        post.waitlist.filter(account=learner, status=WaitlistEntry.Status.WAITING).update(
            status=WaitlistEntry.Status.PROMOTED, resolved_at=timezone.now())
    return response, session


def enroll_learner(post: Post, learner: Account, message: str = '') -> PostResponse:
    """Toma un cupo gratuito de una oferta: queda agendado al instante.

    Quien llama ya validó el cruce de horarios y bloqueó las cuentas (ver `respond` y la lista de espera).
    """
    assert_apply_open(post)
    response = PostResponse.objects.create(post=post, responder=learner, message=message)
    _activate(post, response)
    return response


def _activate(post: Post, response: PostResponse) -> TutoringSession:
    """Confirma el cupo: aquí y solo aquí se agenda, se avisa y se disparan las señales de agendamiento.

    Quien llama bloqueó la publicación y las cuentas, y ya revisó que el cupo siga libre.
    """
    now = timezone.now()
    if post.type == Post.Type.OFFER:
        response.status = ACCEPTED
        response.responded_at = now
        response.save(update_fields=['status', 'responded_at'])
        session = _scheduled_session(post)
        _, tutor_is_new = SessionParticipant.objects.get_or_create(
            session=session, account=post.author, defaults={'role': SessionParticipant.Role.TUTOR})
        SessionParticipant.objects.create(session=session, account=response.responder,
                                          role=SessionParticipant.Role.LEARNER)
        signals.session_scheduled.send(sender=TutoringSession, session_id=session.pk,
                                       account_ids=[response.responder_id] + ([post.author_id] if tutor_is_new else []))
        signals.post_responded.send(sender=PostResponse, post_id=post.pk, response_id=response.pk)
        if session.participants.filter(role=SessionParticipant.Role.LEARNER).count() >= post.capacity:
            post.status = Post.Status.FULL
            post.save(update_fields=['status'])
        return session

    if post.target_tutor_id:  # solicitud directa: el tutor ya la había aceptado
        response.status = ACCEPTED
        response.responded_at = now
        response.save(update_fields=['status', 'responded_at'])
        session = _schedule_pair(post, tutor=response.responder, learner=post.author)
        signals.direct_request_answered.send(sender=Post, post_id=post.pk, accepted=True)
        return session

    # solicitud abierta: el aprendiz eligió a este tutor; los demás postulados quedan descartados
    others = post.responses.filter(status=PENDING).exclude(pk=response.pk)
    rejected_ids = list(others.values_list('pk', flat=True))
    others.update(status=PostResponse.Status.REJECTED, responded_at=now)
    response.status = ACCEPTED
    response.responded_at = now
    response.save(update_fields=['status', 'responded_at'])
    session = _schedule_pair(post, tutor=response.responder, learner=post.author)
    signals.application_chosen.send(sender=PostResponse, post_id=post.pk, accepted_response_id=response.pk,
                                    rejected_response_ids=rejected_ids)
    return session


@invalidates_public
@transaction.atomic
def accept(actor: Account, response_id: int) -> PostResponse:
    """BR-09 y BR-10: el autor elige una postulación; las demás quedan descartadas.

    Sin precio, la elección agenda la tutoría al instante. Con precio, la elección se hace al pagar
    (ver `payments.services.create_request_checkout`): así no queda un tutor elegido sin cobro.
    """
    # Orden global de locks: primero la Post (el id de la postulación solo sirve para llegar a ella).
    post_id = PostResponse.objects.values_list('post_id', flat=True).get(pk=response_id)
    post = Post.objects.select_for_update().get(pk=post_id)
    response = PostResponse.objects.select_related('responder').select_for_update().get(pk=response_id)
    if post.author_id != actor.pk:
        raise DomainError('FORBIDDEN', 'Solo quien publicó puede elegir.', status.HTTP_403_FORBIDDEN)
    if post.status != Post.Status.OPEN or response.status != PENDING:
        raise DomainError('STATE', 'Esta postulación ya no se puede aceptar.')
    if post.starts_at <= timezone.now():
        raise DomainError('EXPIRED', 'La hora de esta solicitud ya pasó: no se puede aceptar.')
    assert_apply_window(post)
    if post.price > 0:
        raise DomainError('PAYMENT_REQUIRED', 'Esta tutoría tiene costo: elige y paga en el mismo paso.',
                          status.HTTP_409_CONFLICT)
    lock_accounts(actor, response.responder)
    assert_free(actor, post.starts_at, post.ends_at, 'Tú', exclude_post=post)
    assert_free(response.responder, post.starts_at, post.ends_at, _first_name(response.responder), exclude_post=post)
    _activate(post, response)
    return response


@invalidates_public
@transaction.atomic
def answer_direct_request(tutor: Account, post_id: int, accepted: bool, *, charge: bool = True) -> PostResponse | None:
    """HU-10: el tutor acepta o rechaza una solicitud que le hicieron directamente.

    Al aceptar con precio, la aceptación queda pendiente hasta que el aprendiz pague: la tutoría se
    agenda cuando Wompi aprueba el pago. `charge=False` solo lo usa `seed_demo` (datos sin cobro).
    """
    post = Post.objects.select_for_update().get(pk=post_id)
    if post.target_tutor_id != tutor.pk:
        raise DomainError('FORBIDDEN', 'Esta solicitud no es para ti.', status.HTTP_403_FORBIDDEN)
    if post.status != Post.Status.OPEN:
        raise DomainError('STATE', 'Esta solicitud ya fue respondida o venció.')
    now = timezone.now()
    if accepted:
        if post.starts_at <= now:
            raise DomainError('EXPIRED', 'La hora de esta solicitud ya pasó: no se puede aceptar.')
        assert_apply_window(post)
    if not accepted:
        PostResponse.objects.create(post=post, responder=tutor, status=PostResponse.Status.REJECTED, responded_at=now)
        post.status = Post.Status.DECLINED
        post.save(update_fields=['status'])
        signals.direct_request_answered.send(sender=Post, post_id=post.pk, accepted=False)
        return None
    if post.responses.filter(status=PENDING).exists():
        raise DomainError('STATE', 'Ya aceptaste esta solicitud. Falta el pago de la persona que la pidió.')
    lock_accounts(tutor, post.author)
    assert_free(tutor, post.starts_at, post.ends_at, 'Tú')
    assert_free(post.author, post.starts_at, post.ends_at, _first_name(post.author))
    response = PostResponse.objects.create(post=post, responder=tutor)
    if post.price > 0 and charge:
        return response
    _activate(post, response)
    return response


def _schedule_pair(post: Post, *, tutor: Account, learner: Account) -> TutoringSession:
    session = _scheduled_session(post)
    session.participants.all().delete()
    SessionParticipant.objects.bulk_create([
        SessionParticipant(session=session, account=tutor, role=SessionParticipant.Role.TUTOR),
        SessionParticipant(session=session, account=learner, role=SessionParticipant.Role.LEARNER),
    ])
    signals.session_scheduled.send(sender=TutoringSession, session_id=session.pk, account_ids=[tutor.pk, learner.pk])
    post.status = Post.Status.FULL
    post.save(update_fields=['status'])
    return session


@invalidates_public
def withdraw(actor: Account, response_id: int) -> None:
    response = PostResponse.objects.get(pk=response_id)
    if response.responder_id != actor.pk:
        raise DomainError('FORBIDDEN', 'No puedes retirar esta postulación.', status.HTTP_403_FORBIDDEN)
    if response.status != PENDING:
        raise DomainError('STATE', 'Solo puedes retirar postulaciones pendientes.')
    response.status = PostResponse.Status.WITHDRAWN
    response.save(update_fields=['status'])


@invalidates_public
@lifecycle.closes_due_sessions  # una clase ya realizada pasa a realizada antes de revisar si se puede retirar
@transaction.atomic
def cancel_post(actor: Account, post_id: int) -> None:
    post = Post.objects.select_for_update().get(pk=post_id)
    if post.author_id != actor.pk:
        raise DomainError('FORBIDDEN', 'Solo quien publicó puede retirarla.', status.HTTP_403_FORBIDDEN)
    now = timezone.now()
    if post.ends_at <= now:
        raise DomainError('STATE', 'La clase ya terminó y no se puede retirar.')
    if post.starts_at <= now:
        raise DomainError('STATE', 'La clase ya empezó y no se puede retirar.')
    assert_cancel_window(post)
    post.status = Post.Status.CANCELLED
    post.cancelled_at = now
    post.save(update_fields=['status', 'cancelled_at'])
    # Una tutoría ya realizada no se cancela: el historial y la reputación quedan como estaban.
    scheduled = post.sessions.filter(status=TutoringSession.Status.SCHEDULED)
    ids = list(scheduled.values_list('pk', flat=True))
    scheduled.update(status=TutoringSession.Status.CANCELLED, cancelled_at=now, cancelled_by_id=actor.pk)
    if ids:
        signals.sessions_cancelled.send(sender=TutoringSession, session_ids=ids, actor_id=actor.pk)


def can_cancel_session(actor: Account, session: TutoringSession, participant: SessionParticipant) -> bool:
    """Quién puede cancelar la tutoría entera.

    En una clase grupal (más de un cupo) solo el tutor o quien publicó cancela la clase para todos.
    El aprendiz que no puede asistir entrega su cupo (`leave_offer`) y la clase sigue para los demás.
    En una tutoría de una sola persona, cualquiera de las dos partes puede cancelarla, como antes.
    """
    if session.post.capacity <= 1:
        return True
    return participant.role == SessionParticipant.Role.TUTOR or actor.pk == session.post.author_id


@invalidates_public
@lifecycle.closes_due_sessions  # una tutoría que ya terminó no se cancela
@transaction.atomic
def cancel_session(actor: Account, session_id: int) -> None:
    """HU-13 (Release 2, ya disponible): cancelar libera el horario de todos."""
    session = TutoringSession.objects.select_for_update().select_related('post').get(pk=session_id)
    participant = session.participants.filter(account=actor).first()
    if participant is None:
        raise DomainError('FORBIDDEN', 'No participas en esta tutoría.', status.HTTP_403_FORBIDDEN)
    if session.status == TutoringSession.Status.COMPLETED:
        raise DomainError('STATE', 'Esta tutoría ya se realizó y no se puede cancelar.')
    if session.status == TutoringSession.Status.CANCELLED:
        return
    if not can_cancel_session(actor, session, participant):
        raise DomainError('FORBIDDEN', 'Solo el tutor o quien publicó puede cancelar la tutoría. '
                          'Si no puedes asistir a una clase con cupos, entrega tu cupo.', status.HTTP_403_FORBIDDEN)
    if session.post.starts_at <= timezone.now():
        raise DomainError('STATE', 'La tutoría ya empezó y no se puede cancelar.')
    assert_cancel_window(session.post)
    session.status = TutoringSession.Status.CANCELLED
    session.cancelled_at = timezone.now()
    session.cancelled_by = actor
    session.save(update_fields=['status', 'cancelled_at', 'cancelled_by'])
    signals.sessions_cancelled.send(sender=TutoringSession, session_ids=[session.pk], actor_id=actor.pk)
