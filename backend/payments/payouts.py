"""Distribución manual de pagos a tutores: solicitud, opiniones, revisión del administrador y envío.

Flujo: PENDING_OPINIONS (llegó la solicitud del tutor, faltan opiniones) → IN_REVIEW (están las dos evidencias)
→ APPROVED o REJECTED (decide el administrador) → SENT (el administrador marcó la transferencia).
Las opiniones son las reseñas de `reviews`: se crean con su propio servicio, no hay una copia aquí.
"""
from datetime import date

from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework import status as http

from accounts import audit
from accounts.models import Account, AdminAuditLog
from config.errors import DomainError
from notifications import inbox
from reviews import services as review_services
from reviews.models import Review
from tutoring.models import SessionParticipant, TutoringSession

from . import evidence, payout_messages, payout_outbox
from .models import Payment, PayoutEvidence, PayoutRequest

P = PayoutRequest.Status
PAID = dict(status=Payment.Status.APPROVED, refund_status=Payment.Refund.NONE)
REASON_MIN, REASON_MAX = 10, 300
REF_MIN, REF_MAX = 3, 80


# ---------- Consultas ----------

def paid_payments(session: TutoringSession):
    """Pagos vigentes de la tutoría: el cobro que de verdad cuenta para el tutor."""
    return Payment.objects.filter(session=session, **PAID).select_related('payer')


def collected_pesos(session: TutoringSession) -> int:
    return sum(p.amount_in_cents for p in paid_payments(session)) // 100


def required_reviewers(payout: PayoutRequest):
    """Estudiantes que deben opinar: los que pagaron al pedirse la solicitud y siguen con un cobro vigente.

    Si un cobro se anula o se reembolsa después, esa persona deja de ser requerida: no bloquea la solicitud.
    """
    paying = paid_payments(payout.session).values('payer_id')
    return payout.expected_reviewers.filter(pk__in=paying)


def _missing_reviewers(payout: PayoutRequest) -> list[Account]:
    """Estudiantes requeridos que todavía no tienen reseña de esta tutoría."""
    done = Review.objects.filter(session_id=payout.session_id).values('reviewer_id')
    return list(required_reviewers(payout).exclude(pk__in=done))


def received_count(payout: PayoutRequest) -> int:
    return required_reviewers(payout).count() - len(_missing_reviewers(payout))


def _locked(payout_id: int) -> PayoutRequest:
    return PayoutRequest.objects.select_for_update().select_related('session__post', 'tutor').get(pk=payout_id)


# ---------- Validaciones compartidas (la API y el admin de Django las usan) ----------

def check_reason(reason) -> str:
    text = (reason or '').strip() if isinstance(reason, str) else ''
    if len(text) < REASON_MIN:
        raise DomainError('REASON_REQUIRED', f'Escribe el motivo del rechazo (mínimo {REASON_MIN} caracteres).')
    if len(text) > REASON_MAX:
        raise DomainError('REASON_TOO_LONG', f'El motivo puede tener hasta {REASON_MAX} caracteres.')
    return text


def check_transfer(sent_on, reference) -> tuple[date, str]:
    ref = (reference or '').strip() if isinstance(reference, str) else ''
    if not REF_MIN <= len(ref) <= REF_MAX:
        raise DomainError('REFERENCE_REQUIRED', f'Escribe la referencia de la transferencia ({REF_MIN} a {REF_MAX} caracteres).')
    if not isinstance(sent_on, date):
        raise DomainError('DATE_REQUIRED', 'Indica la fecha en que se envió el pago.')
    if sent_on > timezone.localdate():
        raise DomainError('FUTURE_DATE', 'La fecha de envío no puede ser futura.')
    return sent_on, ref


def check_charge_still_valid(payout: PayoutRequest) -> None:
    """El cobro que se aprobó sigue vigente: ningún pago anulado ni reembolsado desde entonces.

    Un cobro anulado o reembolsado deja de contar (ver `paid_payments`). Si el monto ya no coincide con el
    aprobado, no se puede marcar la transferencia como enviada: el pago al tutor no corresponde al cobro.
    """
    live = collected_pesos(payout.session)
    if live != payout.amount:
        raise DomainError('CHARGE_CHANGED', f'El cobro cambió después de aprobar la solicitud: eran {payout.amount} COP '
                          f'y ahora son {live} COP (hay pagos anulados o reembolsados). No se puede marcar como enviada.',
                          http.HTTP_409_CONFLICT)


def require_status(payout: PayoutRequest, *allowed: str) -> None:
    if payout.status not in allowed:
        raise DomainError('STATE', f'Esta solicitud está “{payout.get_status_display()}”; no se puede hacer esta acción.',
                          http.HTTP_409_CONFLICT)


def check_decision(payout: PayoutRequest, decision: str, *, reason='', sent_on=None, reference='') -> dict:
    """Valida una decisión del administrador sin guardar nada. Devuelve los datos ya limpios."""
    if decision == 'approve':
        require_status(payout, P.IN_REVIEW)
        return {}
    if decision == 'reject':
        require_status(payout, P.IN_REVIEW)
        return {'reason': check_reason(reason)}
    if decision == 'mark_sent':
        require_status(payout, P.APPROVED)
        check_charge_still_valid(payout)
        sent_on, ref = check_transfer(sent_on, reference)
        return {'sent_on': sent_on, 'reference': ref}
    raise DomainError('INVALID', 'Elige una acción válida.')


# ---------- Transiciones ----------

def _notify_status(payout: PayoutRequest, status: str) -> None:
    pending = len(_missing_reviewers(payout)) if status == P.PENDING_OPINIONS else 0
    msg = payout_messages.for_tutor(payout, status, pending)
    key = f'payout:{payout.pk}:{status}'
    inbox.push(payout.tutor_id, msg.kind, msg.title, msg.body, payout_messages.LINK, key=key)
    payout_outbox.enqueue(payout, payout.tutor, msg.subject, msg.text, f'{key}:{payout.tutor_id}')


def _ask_opinions(payout: PayoutRequest, learners) -> None:
    for learner in learners:
        msg = payout_messages.opinion_request(payout, learner)
        key = f'payout-opinion:{payout.pk}:{learner.pk}'
        inbox.push(learner.pk, msg.kind, msg.title, msg.body, payout_messages.LINK, key=key)
        payout_outbox.enqueue(payout, learner, msg.subject, msg.text, f'{key}:{learner.pk}')


def _move(payout: PayoutRequest, status: str) -> None:
    payout.status = status
    payout.save(update_fields=['status'])
    _notify_status(payout, status)


def _advance(payout: PayoutRequest) -> None:
    """Pasa a revisión cuando ya están todas las opiniones de quienes pagaron."""
    if payout.status == P.PENDING_OPINIONS and not _missing_reviewers(payout):
        _move(payout, P.IN_REVIEW)


# ---------- Tutor: solicitud ----------

@transaction.atomic
def submit_request(tutor: Account, session_id: int, summary, files: list) -> PayoutRequest:
    """El tutor pide el pago de una tutoría realizada: descripción y fotos de la práctica."""
    session = TutoringSession.objects.select_for_update().select_related('post').get(pk=session_id)
    if not session.participants.filter(account=tutor, role=SessionParticipant.Role.TUTOR).exists():
        raise DomainError('FORBIDDEN', 'Solo el tutor de esta tutoría puede pedir el pago.', http.HTTP_403_FORBIDDEN)
    if session.status != TutoringSession.Status.COMPLETED:
        raise DomainError('NOT_COMPLETED', 'Podrás pedir el pago cuando la tutoría se haya realizado.', http.HTTP_409_CONFLICT)
    if session.post.price <= 0:
        raise DomainError('FREE', 'Esta tutoría no tuvo costo, no hay pago que pedir.', http.HTTP_409_CONFLICT)
    if PayoutRequest.objects.filter(session=session).exists():
        raise DomainError('ALREADY_REQUESTED', 'Ya enviaste la solicitud de pago de esta tutoría.', http.HTTP_409_CONFLICT)
    summary = evidence.validate_summary(summary)
    checked = evidence.validate_files(files)  # antes de escribir nada en la base
    payments = list(paid_payments(session))
    if not payments:
        raise DomainError('NO_PAYMENTS', 'Ningún estudiante ha pagado esta tutoría por Wompi.', http.HTTP_409_CONFLICT)
    try:
        with transaction.atomic():
            payout = PayoutRequest.objects.create(session=session, tutor=tutor, summary=summary,
                                                  amount=collected_pesos(session))
    except IntegrityError:
        raise DomainError('ALREADY_REQUESTED', 'Ya enviaste la solicitud de pago de esta tutoría.', http.HTTP_409_CONFLICT)
    payout.expected_reviewers.set([p.payer_id for p in payments])
    for upload, kind, content_type in checked:
        PayoutEvidence.objects.create(payout=payout, kind=kind, file=upload,
                                      original_name=evidence.safe_name(upload.name),
                                      content_type=content_type, size_bytes=upload.size)
    missing = _missing_reviewers(payout)
    if missing:
        payout.status = P.PENDING_OPINIONS
        payout.save(update_fields=['status'])
        _notify_status(payout, P.PENDING_OPINIONS)
        _ask_opinions(payout, missing)
    else:
        _move(payout, P.IN_REVIEW)  # las opiniones llegaron antes que la solicitud
    return payout


# ---------- Estudiante: opinión (reseña) ----------

@transaction.atomic
def record_opinion(learner: Account, session_id: int, rating, comment: str = '') -> Review:
    """La opinión es la reseña de siempre (reviews). Además, puede dejar la solicitud lista para revisión."""
    # Se bloquea la solicitud para que dos opiniones simultáneas no creen la revisión dos veces.
    payout = PayoutRequest.objects.select_for_update().filter(session_id=session_id).first()
    review = review_services.create_review(learner, session_id, rating, comment)
    if payout is not None:
        _advance(payout)
    return review


def advance_all() -> int:
    """Pasa a revisión las solicitudes cuyas opiniones ya llegaron por la ruta de reseñas. Lo corre el comando."""
    moved = 0
    for pk in PayoutRequest.objects.filter(status=P.PENDING_OPINIONS).values_list('pk', flat=True):
        with transaction.atomic():
            payout = _locked(pk)
            before = payout.status
            _advance(payout)
            moved += payout.status != before
    return moved


# ---------- Administrador ----------

@transaction.atomic
def approve(admin: Account, payout_id: int) -> PayoutRequest:
    payout = _locked(payout_id)
    require_status(payout, P.IN_REVIEW)
    live = collected_pesos(payout.session)
    if live != payout.amount:
        raise DomainError('AMOUNT_CHANGED', f'El cobro cambió: al pedir el pago eran {payout.amount} COP y ahora son '
                          f'{live} COP. Revísalo antes de aprobar.', http.HTTP_409_CONFLICT)
    payout.reviewed_by, payout.reviewed_at = admin, timezone.now()
    payout.status = P.APPROVED
    payout.save(update_fields=['status', 'reviewed_by', 'reviewed_at'])
    audit.record(admin, AdminAuditLog.Action.PAYOUT_APPROVED, **_target(payout), detail=f'{payout.amount} COP')
    _notify_status(payout, P.APPROVED)
    return payout


@transaction.atomic
def reject(admin: Account, payout_id: int, reason) -> PayoutRequest:
    payout = _locked(payout_id)
    require_status(payout, P.IN_REVIEW)
    reason = check_reason(reason)
    payout.reviewed_by, payout.reviewed_at = admin, timezone.now()
    payout.status, payout.rejection_reason = P.REJECTED, reason
    payout.save(update_fields=['status', 'rejection_reason', 'reviewed_by', 'reviewed_at'])
    audit.record(admin, AdminAuditLog.Action.PAYOUT_REJECTED, **_target(payout), detail=reason)
    _notify_status(payout, P.REJECTED)
    return payout


@transaction.atomic
def mark_sent(admin: Account, payout_id: int, sent_on, reference) -> PayoutRequest:
    """Se llama después de hacer la transferencia a mano: queda la fecha y la referencia."""
    payout = _locked(payout_id)
    require_status(payout, P.APPROVED)
    check_charge_still_valid(payout)  # el cobro pudo anularse o reembolsarse después de aprobar
    sent_on, reference = check_transfer(sent_on, reference)
    payout.status, payout.sent_on, payout.transfer_reference = P.SENT, sent_on, reference
    payout.sent_by = admin
    payout.save(update_fields=['status', 'sent_on', 'transfer_reference', 'sent_by'])
    audit.record(admin, AdminAuditLog.Action.PAYOUT_SENT, **_target(payout),
                 detail=f'{payout.amount} COP · {sent_on.isoformat()} · ref {reference}')
    _notify_status(payout, P.SENT)
    return payout


def _target(payout: PayoutRequest) -> dict:
    return {'target_type': 'payout', 'target_id': payout.pk,
            'target_label': f'Tutoría {payout.session_id} de {payout.tutor.full_name}'}


# ---------- Vistas por rol (la API las sirve) ----------

def _payout_data(payout: PayoutRequest) -> dict:
    return {
        'id': str(payout.pk), 'status': payout.status, 'status_label': payout.get_status_display(),
        'amount': payout.amount, 'currency': 'COP', 'summary': payout.summary,
        'expected_count': required_reviewers(payout).count(), 'received_count': received_count(payout),
        'rejection_reason': payout.rejection_reason,
        'sent_on': payout.sent_on.isoformat() if payout.sent_on else None,
        'transfer_reference': payout.transfer_reference, 'created_at': payout.created_at.isoformat(),
        'evidences': [{'id': str(e.pk), 'kind': e.kind, 'original_name': e.original_name,
                       'size_bytes': e.size_bytes, 'content_type': e.content_type}
                      for e in PayoutEvidence.objects.filter(payout=payout)],
    }


def tutor_view(session: TutoringSession, user: Account) -> dict:
    payout = PayoutRequest.objects.filter(session=session).first()
    paying = paid_payments(session).count()
    completed = session.status == TutoringSession.Status.COMPLETED
    return {
        'session_id': str(session.pk), 'price': session.post.price, 'currency': 'COP',
        'paying_learners': paying,
        'can_request': completed and session.post.price > 0 and paying > 0 and payout is None,
        'payout': _payout_data(payout) if payout else None,
    }


def learner_view(session: TutoringSession, user: Account) -> dict:
    paid = paid_payments(session).filter(payer=user).exists()
    review = Review.objects.filter(session=session, reviewer=user).first()
    return {
        'session_id': str(session.pk), 'paid': paid,
        'opinion': {'required': paid, 'done': review is not None,
                    'review_id': str(review.pk) if review else None,
                    'rating': review.rating if review else None},
    }


# ---------- Administrador: lista para la revisión (la API la sirve) ----------

def admin_view(payout: PayoutRequest) -> dict:
    """Solicitud completa para el administrador: quién la pide, evidencias y el registro de sus decisiones."""
    return {
        **_payout_data(payout),
        'session_id': str(payout.session_id), 'post_title': payout.session.post.title,
        'tutor_id': str(payout.tutor_id), 'tutor_name': payout.tutor.full_name,
        'tutor_email': payout.tutor.email,
        'reviewed_by': payout.reviewed_by.full_name if payout.reviewed_by_id else None,
        'sent_by': payout.sent_by.full_name if payout.sent_by_id else None,
    }
