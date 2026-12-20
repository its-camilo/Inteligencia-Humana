"""Reglas de las reseñas y de su moderación."""
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework import status

from accounts import audit
from accounts.models import Account, AdminAuditLog
from config.cache import invalidate_public
from config.errors import DomainError
from tutoring import attendance, lifecycle
from tutoring.chat import mask_sensitive
from tutoring.models import SessionParticipant, TutoringSession

from .models import Review

MAX_COMMENT = 500
MIN_REASON = 5


@transaction.atomic
def create_review(actor: Account, session_id: int, rating, comment: str = '') -> Review:
    """Un aprendiz califica al tutor de una tutoría ya realizada. Una vez por tutoría."""
    lifecycle.complete_due_sessions()
    session = TutoringSession.objects.select_for_update().get(pk=session_id)
    me = session.participants.filter(account=actor).first()
    if me is None:
        raise DomainError('FORBIDDEN', 'No participas en esta tutoría.', status.HTTP_403_FORBIDDEN)
    if me.role != SessionParticipant.Role.LEARNER:
        raise DomainError('NOT_LEARNER', 'Solo quien recibió la tutoría puede reseñar al tutor.', status.HTTP_403_FORBIDDEN)
    if session.status != TutoringSession.Status.COMPLETED:
        raise DomainError('NOT_COMPLETED', 'Podrás calificar cuando la tutoría se haya realizado.', status.HTTP_409_CONFLICT)
    if attendance.was_absent(session.pk, actor.pk):  # HU-21: no se califica una clase a la que no se fue
        raise DomainError('ABSENT', 'Quedó registrado que no asististe a esta tutoría, así que no puedes calificarla.',
                          status.HTTP_409_CONFLICT)
    if isinstance(rating, bool) or not isinstance(rating, int) or not 1 <= rating <= 5:
        raise DomainError('INVALID_RATING', 'La calificación debe ser un número entero de 1 a 5.')
    comment = (comment or '').strip()
    if len(comment) > MAX_COMMENT:
        raise DomainError('COMMENT_TOO_LONG', f'El comentario puede tener hasta {MAX_COMMENT} caracteres.')
    comment, _ = mask_sensitive(comment)  # sin teléfonos, correos ni enlaces de contacto
    tutor = session.participants.get(role=SessionParticipant.Role.TUTOR).account
    try:
        with transaction.atomic():
            review = Review.objects.create(session=session, reviewer=actor, tutor=tutor, rating=rating, comment=comment)
    except IntegrityError:
        raise DomainError('ALREADY_REVIEWED', 'Ya calificaste esta tutoría.', status.HTTP_409_CONFLICT)
    invalidate_public()  # el promedio sale en la búsqueda de tutores
    return review


@transaction.atomic
def moderate(admin: Account, review_id: int, hide: bool, reason: str = '') -> Review:
    """Oculta (con motivo obligatorio) o restaura una reseña. Queda en el registro de auditoría."""
    reason = (reason or '').strip()
    if hide and len(reason) < MIN_REASON:
        raise DomainError('REASON_REQUIRED', f'Escribe el motivo para ocultarla (mínimo {MIN_REASON} caracteres).')
    review = Review.objects.select_for_update().select_related('tutor', 'reviewer').get(pk=review_id)
    review.status = Review.Status.HIDDEN if hide else Review.Status.VISIBLE
    review.moderation_reason = reason if hide else ''
    review.moderated_by, review.moderated_at = admin, timezone.now()
    review.save(update_fields=['status', 'moderation_reason', 'moderated_by', 'moderated_at'])
    audit.record(admin, AdminAuditLog.Action.REVIEW_HIDDEN if hide else AdminAuditLog.Action.REVIEW_RESTORED,
                 target_type='review', target_id=review.pk,
                 target_label=f'{review.rating}★ de {review.reviewer.full_name} a {review.tutor.full_name}',
                 detail=reason)
    invalidate_public()
    return review
