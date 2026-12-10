"""Reglas de negocio de las tutorías (capa de servicios).

Las vistas solo traducen HTTP y llaman a estas funciones; aquí no hay nada de HTTP.
Las reglas BR-xx vienen del Workshop 2 y son las mismas que valida el front en
frontend/src/domain/rules.ts (el front avisa rápido, el backend garantiza).
"""
from django.db import transaction
from django.utils import timezone
from rest_framework import status

from accounts.models import Account
from config.cache import invalidates_public
from config.errors import DomainError

from . import lifecycle, signals
from .models import Post, PostResponse, SessionParticipant, TutoringSession

MAX_OFFER_CAPACITY = 30


def expire_old_posts() -> None:
    Post.objects.filter(status=Post.Status.OPEN, starts_at__lt=timezone.now()).update(status=Post.Status.EXPIRED)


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
    fits = profile.availability.filter(starts_at__lte=data['starts_at'], ends_at__gte=data['ends_at']).exists()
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
def respond(actor: Account, post_id: int, message: str) -> PostResponse:
    """Postularse a una solicitud abierta o tomar un cupo de una oferta."""
    post = Post.objects.select_for_update().get(pk=post_id)
    if post.author_id == actor.pk:
        raise DomainError('OWN_POST', 'Es tu publicación.')  # BR-08
    if post.status != Post.Status.OPEN or post.target_tutor_id:
        raise DomainError('CLOSED', 'Esta publicación ya no recibe respuestas.')
    if post.type == Post.Type.REQUEST and not actor.is_active_tutor:
        raise DomainError('NOT_TUTOR', 'Activa tu perfil de tutor para postularte a solicitudes.')  # BR-06
    if post.type == Post.Type.REQUEST and len(message.strip()) < 20:
        raise DomainError('INVALID', 'Cuenta en al menos 20 caracteres por qué puedes ayudar.')
    if post.responses.filter(responder=actor).exclude(status=PostResponse.Status.WITHDRAWN).exists():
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

    # Oferta: la inscripción se confirma al instante mientras haya cupo.
    # El tutor autor también debe estar libre; exclude_post evita chocar con la sesión de esta oferta.
    assert_free(post.author, post.starts_at, post.ends_at, _first_name(post.author), exclude_post=post)
    return enroll_learner(post, actor, message.strip())


def enroll_learner(post: Post, learner: Account, message: str = '') -> PostResponse:
    """Toma un cupo de una oferta: respuesta aceptada, tutoría programada y, si se llenó, FULL.

    Quien llama ya validó el cruce de horarios y bloqueó las cuentas (ver `respond` y la lista de espera).
    """
    response = PostResponse.objects.create(post=post, responder=learner, message=message,
                                           status=PostResponse.Status.ACCEPTED, responded_at=timezone.now())
    session = _scheduled_session(post)
    _, tutor_is_new = SessionParticipant.objects.get_or_create(session=session, account=post.author,
                                                               defaults={'role': SessionParticipant.Role.TUTOR})
    SessionParticipant.objects.create(session=session, account=learner, role=SessionParticipant.Role.LEARNER)
    signals.session_scheduled.send(sender=TutoringSession, session_id=session.pk,
                                   account_ids=[learner.pk] + ([post.author_id] if tutor_is_new else []))
    signals.post_responded.send(sender=PostResponse, post_id=post.pk, response_id=response.pk)
    learners = session.participants.filter(role=SessionParticipant.Role.LEARNER).count()
    if learners >= post.capacity:
        post.status = Post.Status.FULL
        post.save(update_fields=['status'])
    return response


@invalidates_public
@transaction.atomic
def accept(actor: Account, response_id: int) -> TutoringSession:
    """BR-09 y BR-10: el autor elige una postulación; las demás quedan descartadas."""
    # Orden global de locks: primero la Post (el id de la postulación solo sirve para llegar a ella).
    post_id = PostResponse.objects.values_list('post_id', flat=True).get(pk=response_id)
    post = Post.objects.select_for_update().get(pk=post_id)
    response = PostResponse.objects.select_related('responder').select_for_update().get(pk=response_id)
    if post.author_id != actor.pk:
        raise DomainError('FORBIDDEN', 'Solo quien publicó puede elegir.', status.HTTP_403_FORBIDDEN)
    if post.status != Post.Status.OPEN or response.status != PostResponse.Status.PENDING:
        raise DomainError('STATE', 'Esta postulación ya no se puede aceptar.')
    lock_accounts(actor, response.responder)
    assert_free(actor, post.starts_at, post.ends_at, 'Tú', exclude_post=post)
    assert_free(response.responder, post.starts_at, post.ends_at, _first_name(response.responder), exclude_post=post)

    now = timezone.now()
    others = post.responses.filter(status=PostResponse.Status.PENDING).exclude(pk=response.pk)
    rejected_ids = list(others.values_list('pk', flat=True))
    others.update(status=PostResponse.Status.REJECTED, responded_at=now)
    response.status = PostResponse.Status.ACCEPTED
    response.responded_at = now
    response.save(update_fields=['status', 'responded_at'])
    session = _schedule_pair(post, tutor=response.responder, learner=actor)
    signals.application_chosen.send(sender=PostResponse, post_id=post.pk, accepted_response_id=response.pk,
                                    rejected_response_ids=rejected_ids)
    return session


@invalidates_public
@transaction.atomic
def answer_direct_request(tutor: Account, post_id: int, accepted: bool) -> None:
    """HU-10: el tutor acepta o rechaza una solicitud que le hicieron directamente."""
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
        return
    lock_accounts(tutor, post.author)
    assert_free(tutor, post.starts_at, post.ends_at, 'Tú')
    assert_free(post.author, post.starts_at, post.ends_at, _first_name(post.author))
    PostResponse.objects.create(post=post, responder=tutor, status=PostResponse.Status.ACCEPTED, responded_at=now)
    _schedule_pair(post, tutor=tutor, learner=post.author)
    signals.direct_request_answered.send(sender=Post, post_id=post.pk, accepted=True)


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
