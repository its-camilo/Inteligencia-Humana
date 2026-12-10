"""Reglas de negocio de las tutorías (capa de servicios).

Las vistas solo traducen HTTP y llaman a estas funciones; aquí no hay nada de HTTP.
Las reglas BR-xx vienen del Workshop 2 y son las mismas que valida el front en
frontend/src/domain/rules.ts (el front avisa rápido, el backend garantiza).
"""
from datetime import timedelta
from functools import wraps

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import status

from accounts.availability import covers_any
from accounts.models import Account
from config.cache import invalidate_public, invalidates_public
from config.errors import DomainError
from payments import wompi

from . import lifecycle, signals
from .models import Post, PostResponse, SessionParticipant, TutoringSession, WaitlistEntry

MAX_OFFER_CAPACITY = 30
# Tiempo que se aparta un cupo mientras la persona paga en Wompi. payments.services usa el mismo valor
# para reutilizar el checkout abierto.
RESERVATION_TTL = timedelta(minutes=30)
AWAITING = PostResponse.Status.AWAITING_PAYMENT


def expire_old_posts() -> None:
    Post.objects.filter(status=Post.Status.OPEN, starts_at__lt=timezone.now()).update(status=Post.Status.EXPIRED)
    release_expired_reservations()


def releases_expired(func):
    """Libera las reservas vencidas ANTES de la transacción de `func`, para que cuenten bien el cupo."""
    @wraps(func)
    def wrapper(*args, **kwargs):
        release_expired_reservations()
        return func(*args, **kwargs)
    return wrapper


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
    """BR-10: nadie puede tener dos tutorías programadas que se crucen.

    Una reserva vigente (esperando pago) también ocupa el horario: así no se paga dos clases que se cruzan.
    """
    busy = SessionParticipant.objects.filter(
        account=account,
        session__status=TutoringSession.Status.SCHEDULED,
        session__post__starts_at__lt=ends_at,
        session__post__ends_at__gt=starts_at,
    )
    reserved = PostResponse.objects.filter(
        Q(responder=account) | Q(post__author=account), status=AWAITING, payment_due_at__gt=timezone.now(),
        post__starts_at__lt=ends_at, post__ends_at__gt=starts_at)
    if exclude_post is not None:
        busy = busy.exclude(session__post=exclude_post)
        reserved = reserved.exclude(post=exclude_post)
    if busy.exists() or reserved.exists():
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
@releases_expired
@transaction.atomic
def respond(actor: Account, post_id: int, message: str, *, charge: bool = True) -> PostResponse:
    """Postularse a una solicitud abierta o tomar un cupo de una oferta.

    En una oferta con precio, el cupo queda reservado mientras la persona paga (ver `reserve_offer_seat`).
    `charge=False` solo lo usa `seed_demo`: agenda sin cobro, como en los datos de ejemplo.
    """
    post = Post.objects.select_for_update().get(pk=post_id)
    if post.author_id == actor.pk:
        raise DomainError('OWN_POST', 'Es tu publicación.')  # BR-08
    if post.status != Post.Status.OPEN or post.target_tutor_id or post.starts_at <= timezone.now():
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
        raise DomainError('FULL', 'No quedan cupos: están tomados o reservados por quienes pagan.',
                          status.HTTP_409_CONFLICT)
    if post.price > 0 and charge:
        return reserve_offer_seat(post, actor, message.strip())
    return enroll_learner(post, actor, message.strip())


# ---------- Cupos y reservas ----------

def seats_taken(post: Post, exclude_response_id: int | None = None) -> int:
    """Cupos ocupados: aprendices ya agendados más reservas vigentes (pagando dentro de su plazo)."""
    learners = SessionParticipant.objects.filter(
        session__post=post, session__status=TutoringSession.Status.SCHEDULED,
        role=SessionParticipant.Role.LEARNER).count()
    live = live_reservations(post)
    if exclude_response_id is not None:
        live = live.exclude(pk=exclude_response_id)
    return learners + live.count()


def live_reservations(post: Post):
    """Reservas de la publicación cuyo plazo de pago todavía no venció."""
    return post.responses.filter(status=AWAITING, payment_due_at__gt=timezone.now())


def _require_payments() -> None:
    """Una tutoría con precio no se confirma sin cobro: si Wompi no está configurado, no se reserva."""
    if not wompi.is_configured():
        raise DomainError('PAYMENTS_DISABLED',
                          'Los pagos en línea no están disponibles por ahora. Esta tutoría tiene costo y no se puede confirmar sin pago.',
                          status.HTTP_503_SERVICE_UNAVAILABLE)


def _hold(response: PostResponse, post: Post) -> PostResponse:
    """Aparta el cupo hasta 30 min o hasta que empiece la tutoría, lo que pase primero."""
    now = timezone.now()
    response.status = AWAITING
    response.payment_due_at = min(now + RESERVATION_TTL, post.starts_at)
    response.responded_at = now
    response.save(update_fields=['status', 'payment_due_at', 'responded_at'])
    return response


def reserve_offer_seat(post: Post, learner: Account, message: str = '') -> PostResponse:
    """Oferta con precio: el aprendiz aparta el cupo y debe pagar antes de quedar agendado."""
    _require_payments()
    response = PostResponse.objects.create(post=post, responder=learner, message=message)
    return _hold(response, post)


def release_reservation(response: PostResponse) -> None:
    """Libera una reserva que no se pagó. Quien llama ya bloqueó la publicación.

    Ofertas y solicitudes directas: la reserva pasa a RELEASED y el cupo vuelve a estar libre.
    Solicitud abierta: el tutor elegido vuelve a la lista de postulaciones pendientes, para que el aprendiz
    pueda elegirlo otra vez.
    """
    post = response.post
    if post.type == Post.Type.REQUEST and not post.target_tutor_id:
        response.status = PostResponse.Status.PENDING
        response.responded_at = None
    else:
        response.status = PostResponse.Status.RELEASED
    response.payment_due_at = None
    response.save(update_fields=['status', 'payment_due_at', 'responded_at'])
    if post.type == Post.Type.OFFER:
        # Quien vino de la fila pierde su turno; puede volver a entrar a la lista si sigue habiendo clase.
        WaitlistEntry.objects.filter(post=post, account_id=response.responder_id,
                                     status=WaitlistEntry.Status.PROMOTED).update(
            status=WaitlistEntry.Status.LEFT, resolved_at=timezone.now())


def release_if_unpaid(response_id: int) -> None:
    """Wompi rechazó el intento de pago: libera el cupo si la reserva sigue esperando pago.

    Quien llama ya bloqueó la publicación de la reserva (orden: publicación, luego pago).
    """
    from .scheduling import promote_waitlist  # import tardío: scheduling importa este módulo

    response = PostResponse.objects.select_related('post').select_for_update().get(pk=response_id)
    if response.status != AWAITING:
        return
    release_reservation(response)
    if response.post.type == Post.Type.OFFER:
        promote_waitlist(response.post)


def release_expired_reservations(now=None) -> int:
    """Libera las reservas cuyo plazo venció sin pago. Idempotente. Devuelve cuántas liberó."""
    now = now or timezone.now()
    from .scheduling import promote_waitlist  # import tardío: scheduling importa este módulo

    post_ids = sorted(set(PostResponse.objects.filter(status=AWAITING, payment_due_at__lte=now)
                          .values_list('post_id', flat=True)))
    released = 0
    for post_id in post_ids:
        with transaction.atomic():
            post = Post.objects.select_for_update().get(pk=post_id)  # mismo orden de bloqueo: primero la publicación
            due = list(post.responses.select_for_update().filter(status=AWAITING, payment_due_at__lte=now))
            for response in due:
                response.post = post
                release_reservation(response)
                released += 1
            if post.type == Post.Type.OFFER and due:
                promote_waitlist(post)
    if released:
        invalidate_public()  # el conteo de respuestas de la cartelera cambió
    return released


def _activate(post: Post, response: PostResponse) -> TutoringSession:
    """Confirma el cupo: aquí y solo aquí se agenda, se avisa y se disparan las señales de agendamiento.

    Quien llama bloqueó la publicación y las cuentas, y ya revisó que el cupo siga libre.
    """
    now = timezone.now()
    if post.type == Post.Type.OFFER:
        response.status = PostResponse.Status.ACCEPTED
        response.responded_at = now
        response.payment_due_at = None
        response.save(update_fields=['status', 'responded_at', 'payment_due_at'])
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
        response.status = PostResponse.Status.ACCEPTED
        response.responded_at = now
        response.payment_due_at = None
        response.save(update_fields=['status', 'responded_at', 'payment_due_at'])
        session = _schedule_pair(post, tutor=response.responder, learner=post.author)
        signals.direct_request_answered.send(sender=Post, post_id=post.pk, accepted=True)
        return session

    # solicitud abierta: el aprendiz eligió a este tutor; los demás postulados quedan descartados
    others = post.responses.filter(status=PostResponse.Status.PENDING).exclude(pk=response.pk)
    rejected_ids = list(others.values_list('pk', flat=True))
    others.update(status=PostResponse.Status.REJECTED, responded_at=now)
    response.status = PostResponse.Status.ACCEPTED
    response.responded_at = now
    response.payment_due_at = None
    response.save(update_fields=['status', 'responded_at', 'payment_due_at'])
    session = _schedule_pair(post, tutor=response.responder, learner=post.author)
    signals.application_chosen.send(sender=PostResponse, post_id=post.pk, accepted_response_id=response.pk,
                                    rejected_response_ids=rejected_ids)
    return session


def _confirmable(post: Post, response: PostResponse) -> bool:
    """¿Se puede confirmar este cupo ahora? Se revisa al pagar: el horario o el cupo pudieron cambiar."""
    now = timezone.now()
    if post.status in (Post.Status.CANCELLED, Post.Status.EXPIRED, Post.Status.DECLINED) or post.starts_at <= now:
        return False
    if post.type == Post.Type.OFFER:
        if seats_taken(post, exclude_response_id=response.pk) >= post.capacity:
            return False
        learner, tutor = response.responder, post.author
    else:
        if post.status != Post.Status.OPEN:
            return False
        if live_reservations(post).exclude(pk=response.pk).exists():
            return False
        learner, tutor = post.author, response.responder
    try:
        assert_free(learner, post.starts_at, post.ends_at, 'Tú' if learner.pk == post.author_id else _first_name(learner),
                    exclude_post=post)
        assert_free(tutor, post.starts_at, post.ends_at, 'Tú' if tutor.pk == post.author_id else _first_name(tutor),
                    exclude_post=post)
    except DomainError:
        return False
    return True


def confirm_paid_reservation(response_id: int, payer_id: int) -> TutoringSession | None:
    """El pago de la reserva fue aprobado: confirma el cupo. Devuelve la tutoría, o None si ya no se puede.

    None significa que hay que devolver el dinero (el cupo se perdió o el pago no corresponde a la reserva).
    Quien llama debe haber bloqueado la publicación de la reserva antes.
    """
    response = PostResponse.objects.select_related('post').select_for_update().get(pk=response_id)
    post = response.post
    learner_id = response.responder_id if post.type == Post.Type.OFFER else post.author_id
    if payer_id != learner_id or response.status not in (AWAITING, PostResponse.Status.RELEASED,
                                                         PostResponse.Status.PENDING):
        return None
    lock_accounts(post.author, response.responder)
    if not _confirmable(post, response):
        return None
    session = _activate(post, response)
    if post.type == Post.Type.OFFER and post.price > 0 and post.waitlist.filter(
            account_id=learner_id, status=WaitlistEntry.Status.PROMOTED).exists():
        signals.waitlist_promoted.send(sender=WaitlistEntry, post_id=post.pk, account_id=learner_id)
    return session


def enroll_learner(post: Post, learner: Account, message: str = '') -> PostResponse:
    """Toma un cupo gratuito de una oferta: queda agendado al instante.

    Quien llama ya validó el cruce de horarios y bloqueó las cuentas (ver `respond` y la lista de espera).
    """
    response = PostResponse.objects.create(post=post, responder=learner, message=message)
    _activate(post, response)
    return response


def _live_reservation_exists(post: Post) -> bool:
    return live_reservations(post).exists()


@invalidates_public
@releases_expired
@transaction.atomic
def accept(actor: Account, response_id: int) -> PostResponse:
    """BR-09 y BR-10: el autor elige una postulación; las demás quedan descartadas.

    Con precio, el tutor elegido queda reservado hasta que el aprendiz pague; las demás postulaciones
    siguen pendientes hasta que la elección se confirme.
    """
    # Orden global de locks: primero la Post (el id de la postulación solo sirve para llegar a ella).
    post_id = PostResponse.objects.values_list('post_id', flat=True).get(pk=response_id)
    post = Post.objects.select_for_update().get(pk=post_id)
    response = PostResponse.objects.select_related('responder').select_for_update().get(pk=response_id)
    if post.author_id != actor.pk:
        raise DomainError('FORBIDDEN', 'Solo quien publicó puede elegir.', status.HTTP_403_FORBIDDEN)
    if post.status != Post.Status.OPEN or response.status != PostResponse.Status.PENDING:
        raise DomainError('STATE', 'Esta postulación ya no se puede aceptar.')
    if _live_reservation_exists(post):
        raise DomainError('STATE', 'Ya elegiste a alguien y está pendiente de pago.')
    lock_accounts(actor, response.responder)
    assert_free(actor, post.starts_at, post.ends_at, 'Tú', exclude_post=post)
    assert_free(response.responder, post.starts_at, post.ends_at, _first_name(response.responder), exclude_post=post)
    if post.price > 0:
        _require_payments()
        return _hold(response, post)
    _activate(post, response)
    return response


@invalidates_public
@releases_expired
@transaction.atomic
def answer_direct_request(tutor: Account, post_id: int, accepted: bool, *, charge: bool = True) -> PostResponse | None:
    """HU-10: el tutor acepta o rechaza una solicitud que le hicieron directamente.

    Al aceptar con precio, la tutoría queda reservada para el aprendiz hasta que pague.
    `charge=False` solo lo usa `seed_demo` (datos de ejemplo sin cobro).
    """
    post = Post.objects.select_for_update().get(pk=post_id)
    if post.target_tutor_id != tutor.pk:
        raise DomainError('FORBIDDEN', 'Esta solicitud no es para ti.', status.HTTP_403_FORBIDDEN)
    if post.status != Post.Status.OPEN:
        raise DomainError('STATE', 'Esta solicitud ya fue respondida o venció.')
    now = timezone.now()
    if not accepted:
        PostResponse.objects.create(post=post, responder=tutor, status=PostResponse.Status.REJECTED, responded_at=now)
        post.status = Post.Status.DECLINED
        post.save(update_fields=['status'])
        signals.direct_request_answered.send(sender=Post, post_id=post.pk, accepted=False)
        return None
    if _live_reservation_exists(post):
        raise DomainError('STATE', 'Esta solicitud ya tiene una tutoría esperando pago.')
    lock_accounts(tutor, post.author)
    assert_free(tutor, post.starts_at, post.ends_at, 'Tú')
    assert_free(post.author, post.starts_at, post.ends_at, _first_name(post.author))
    response = PostResponse.objects.create(post=post, responder=tutor)
    if post.price > 0 and charge:
        _require_payments()
        return _hold(response, post)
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
    if response.status != PostResponse.Status.PENDING:
        raise DomainError('STATE', 'Solo puedes retirar postulaciones pendientes.')
    response.status = PostResponse.Status.WITHDRAWN
    response.save(update_fields=['status'])


@invalidates_public
@transaction.atomic
def cancel_post(actor: Account, post_id: int) -> None:
    post = Post.objects.select_for_update().get(pk=post_id)
    if post.author_id != actor.pk:
        raise DomainError('FORBIDDEN', 'Solo quien publicó puede retirarla.', status.HTTP_403_FORBIDDEN)
    post.status = Post.Status.CANCELLED
    post.save(update_fields=['status'])
    # Las reservas sin pagar se sueltan. Si el pago llega después, se devuelve (no hay cupo que confirmar).
    post.responses.filter(status=AWAITING).update(status=PostResponse.Status.RELEASED, payment_due_at=None)
    # Una tutoría ya realizada no se cancela: el historial y la reputación quedan como estaban.
    scheduled = post.sessions.filter(status=TutoringSession.Status.SCHEDULED)
    ids = list(scheduled.values_list('pk', flat=True))
    scheduled.update(status=TutoringSession.Status.CANCELLED)
    if ids:
        signals.sessions_cancelled.send(sender=TutoringSession, session_ids=ids, actor_id=actor.pk)


@invalidates_public
@lifecycle.closes_due_sessions  # una tutoría que ya terminó no se cancela
@transaction.atomic
def cancel_session(actor: Account, session_id: int) -> None:
    """HU-13 (Release 2, ya disponible): cancelar libera el horario de todos."""
    session = TutoringSession.objects.select_for_update().get(pk=session_id)
    if not session.participants.filter(account=actor).exists():
        raise DomainError('FORBIDDEN', 'No participas en esta tutoría.', status.HTTP_403_FORBIDDEN)
    if session.status == TutoringSession.Status.COMPLETED:
        raise DomainError('STATE', 'Esta tutoría ya se realizó y no se puede cancelar.')
    if session.status == TutoringSession.Status.CANCELLED:
        return
    session.status = TutoringSession.Status.CANCELLED
    session.save(update_fields=['status'])
    signals.sessions_cancelled.send(sender=TutoringSession, session_ids=[session.pk], actor_id=actor.pk)
