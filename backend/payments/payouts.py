"""Distribución manual de pagos a tutores: solicitud, opiniones, revisión del administrador y envío.

Flujo: PENDING_OPINIONS (llegó la solicitud del tutor, faltan opiniones) → IN_REVIEW (están las dos evidencias)
→ APPROVED o REJECTED (decide el administrador) → SENT (el administrador marcó la transferencia).
Las opiniones son las reseñas de `reviews`: se crean con su propio servicio, no hay una copia aquí.
"""
import logging
import re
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

from . import dispersions, evidence, payout_messages, payout_outbox, services
from .dispersions import DispersionError
from .models import Payment, PayoutEvidence, PayoutRequest, tutor_share

logger = logging.getLogger(__name__)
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
            collected = collected_pesos(session)
            payout = PayoutRequest.objects.create(session=session, tutor=tutor, summary=summary,
                                                  amount=collected, tutor_amount=tutor_share(collected))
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

def approve(admin: Account, payout_id: int) -> PayoutRequest:
    """Aprueba la solicitud y, si hay credenciales de Wompi, le manda el pago al tutor.

    El envío va después de confirmar la aprobación: una llamada de red no debe retener la fila ni deshacerla.
    Si el envío no sale, la solicitud queda aprobada para envío a mano y el motivo queda en `dispersion_error`.
    """
    payout = _approve_locked(admin, payout_id)
    _send_by_wompi(payout.pk, admin)
    payout.refresh_from_db()
    return payout


@transaction.atomic
def _approve_locked(admin: Account, payout_id: int) -> PayoutRequest:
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


# ---------- Envío automático por Wompi (Pagos a Terceros) ----------

@transaction.atomic
def _claim_for_wompi(payout_id: int) -> dict | None:
    """Marca el intento antes de llamar a Wompi. Devuelve los datos del envío, o None si no toca enviar.

    Si el tutor no tiene celular válido o el cobro cambió, lanza DispersionError sin marcar nada: queda manual.
    """
    payout = _locked(payout_id)
    if payout.status != P.APPROVED or payout.dispersion_attempted_at or payout.wompi_payout_id:
        return None
    if collected_pesos(payout.session) != payout.amount:
        raise DispersionError('El cobro cambió después de aprobar la solicitud. Envío manual.')
    phone = dispersions.normalize_phone(payout.tutor.phone)
    if phone is None:
        raise DispersionError('El tutor no tiene un celular válido en su perfil (Nequi o Bre-B). Envío manual.')
    payout.dispersion_attempted_at = timezone.now()
    payout.save(update_fields=['dispersion_attempted_at'])
    return {'payout_id': payout.pk, 'session_id': payout.session_id, 'name': payout.tutor.full_name,
            'email': payout.tutor.email, 'phone': phone, 'amount_pesos': payout.tutor_amount}


def _record_dispersion_error(payout_id: int, message: str) -> None:
    logger.warning('Solicitud de pago %s sin envío automático: %s', payout_id, message)
    PayoutRequest.objects.filter(pk=payout_id).update(dispersion_error=message[:300])


def _send_by_wompi(payout_id: int, admin: Account) -> None:
    """Envía el pago al tutor por Wompi. Nunca lanza: si no sale, el envío queda para hacerse a mano."""
    if not dispersions.is_configured():
        return  # sin credenciales el sistema se comporta como antes: envío manual
    try:
        job = _claim_for_wompi(payout_id)
        if job is None:
            return
        sent = dispersions.send_to_tutor(**job)
    except DispersionError as error:
        _record_dispersion_error(payout_id, str(error))
        return
    except Exception:
        logger.exception('Solicitud de pago %s: error inesperado al enviar por Wompi', payout_id)
        _record_dispersion_error(payout_id, f'Error inesperado al enviar. {dispersions.UNCERTAIN_TAIL}')
        return
    try:
        _mark_sent_by_wompi(payout_id, sent, admin)
    except Exception:
        # Wompi ya aceptó el envío: no se puede deshacer. El candado (`dispersion_attempted_at`) evita reenviarlo.
        logger.exception('Solicitud de pago %s: Wompi aceptó la dispersión %s pero no se pudo registrar',
                         payout_id, sent.wompi_payout_id)


@transaction.atomic
def _mark_sent_by_wompi(payout_id: int, sent: dispersions.Sent, admin: Account) -> None:
    payout = _locked(payout_id)
    if payout.status != P.APPROVED:
        logger.error('Solicitud de pago %s: Wompi aceptó el envío %s pero el estado es %s',
                     payout_id, sent.wompi_payout_id, payout.status)
        return
    payout.status = P.SENT
    payout.sent_on = timezone.localdate()
    payout.transfer_reference = f'Wompi {sent.method} {sent.wompi_payout_id}'[:80]
    payout.wompi_payout_id = sent.wompi_payout_id
    payout.dispersion_error = ''
    payout.save(update_fields=['status', 'sent_on', 'transfer_reference', 'wompi_payout_id', 'dispersion_error'])
    audit.record(admin, AdminAuditLog.Action.PAYOUT_SENT, **_target(payout),
                 detail=f'{payout.amount} COP · Wompi {sent.method} · {sent.wompi_payout_id}')
    _notify_status(payout, P.SENT)


# ---------- Eventos de Pagos a Terceros (webhook de Wompi) ----------
# Wompi informa el resultado final del lote (`payout.updated`) y de la transacción (`transaction.updated`).
# Ninguna ruta de este bloque vuelve a dispersar: solo registra el veredicto y, si falló, devuelve la solicitud
# a revisión manual con el motivo. `dispersion_attempted_at` sigue marcado, así que `_claim_for_wompi` no se repite.

WOMPI_CONFIRMED = frozenset({'TOTAL_PAYMENT', 'APPROVED'})
WOMPI_FAILED = frozenset({'FAILED', 'REJECTED', 'NOT_APPROVED', 'PARTIAL_PAYMENT'})
# Referencia que mandamos al crear el lote: `ih-payout-<id solicitud>-nequi` o `-breb`.
WOMPI_REFERENCE = re.compile(r'^ih-payout-(\d+)-(?:nequi|breb)$')


def _wompi_outcome(status: str) -> str | None:
    if status in WOMPI_CONFIRMED:
        return 'CONFIRMED'
    if status in WOMPI_FAILED:
        return 'FAILED'
    return None  # PENDING, PROCESSING, PENDING_APPROVAL: todavía no hay veredicto


def _as_dict(value) -> dict:
    return value if isinstance(value, dict) else {}


def _find_by_wompi(wompi_id: str, reference: str) -> PayoutRequest | None:
    """Busca la solicitud por el id de Wompi guardado al dispersar; si no está, por la referencia que mandamos."""
    if wompi_id:
        found = PayoutRequest.objects.filter(wompi_payout_id=wompi_id).first()
        if found is not None:
            return found
    match = WOMPI_REFERENCE.match(reference or '')
    return PayoutRequest.objects.filter(pk=int(match.group(1))).first() if match else None


def _failure_text(reason: dict, status: str) -> str:
    detail = ' '.join(str(reason.get(key) or reason.get(alt) or '').strip()
                      for key, alt in (('code', 'code'), ('description', 'message'))).strip()
    text = f'Wompi reportó el envío como {status}'
    if detail:
        text += f' ({detail})'
    return f'{text}. Revisa el panel de Wompi y envíalo a mano o regístralo.'[:300]


@transaction.atomic
def _apply_wompi_verdict(payout_id: int, wompi_id: str, status: str, outcome: str, failure: str) -> str:
    payout = _locked(payout_id)
    stored = _wompi_outcome(payout.wompi_status)
    if stored == outcome:
        return 'duplicate'  # evento repetido o ya registrado: no cambia nada
    if stored is not None:
        logger.error('Solicitud de pago %s: Wompi cambió de %s a %s (%s). Se conserva el primero.',
                     payout_id, payout.wompi_status, status, wompi_id)
        return 'conflict'
    if payout.wompi_payout_id and wompi_id and payout.wompi_payout_id != wompi_id:
        logger.error('Solicitud de pago %s: el id de Wompi no coincide con el guardado.', payout_id)
        return 'conflict'

    payout.wompi_status = status
    payout.wompi_payout_id = payout.wompi_payout_id or wompi_id
    fields = ['wompi_status', 'wompi_payout_id']
    if outcome == 'CONFIRMED':
        payout.dispersion_error = ''
        if payout.status == P.APPROVED:
            # Wompi movió el dinero aunque el envío quedó sin registrar (timeout). Se marca enviada para no pagarla dos veces.
            payout.status, payout.sent_on = P.SENT, timezone.localdate()
            payout.transfer_reference = f'Wompi {wompi_id}'[:80]
            fields += ['status', 'sent_on', 'transfer_reference']
            payout.save(update_fields=fields + ['dispersion_error'])
            logger.info('Solicitud de pago %s: Wompi confirmó el envío %s.', payout_id, wompi_id)
            _notify_status(payout, P.SENT)
            return 'confirmed'
        if payout.status == P.SENT and not payout.transfer_reference.startswith('Wompi '):
            # El administrador ya lo transfirió a mano y Wompi también lo envió: posible pago doble.
            payout.dispersion_error = 'Wompi también confirmó un envío de esta solicitud, que ya se marcó a mano. Revisar: posible pago doble.'
            payout.save(update_fields=fields + ['dispersion_error'])
            logger.error('Solicitud de pago %s: confirmación de Wompi sobre un envío manual.', payout_id)
            return 'flagged'
        payout.save(update_fields=fields + ['dispersion_error'])
        return 'confirmed'

    if payout.status == P.SENT and payout.transfer_reference.startswith('Wompi '):
        # Wompi no movió el dinero: la solicitud vuelve a revisión manual con el motivo. Nunca se reenvía sola.
        payout.status, payout.sent_on, payout.transfer_reference = P.APPROVED, None, ''
        payout.dispersion_error = failure
        fields += ['status', 'sent_on', 'transfer_reference']
        payout.save(update_fields=fields + ['dispersion_error'])
        logger.warning('Solicitud de pago %s: Wompi reportó fallo (%s). Vuelve a revisión manual.', payout_id, status)
        return 'reopened'
    if payout.status == P.APPROVED:
        payout.dispersion_error = failure
        payout.save(update_fields=fields + ['dispersion_error'])
        return 'flagged'
    # Ya enviada a mano u otro estado: solo queda registrado el veredicto.
    payout.save(update_fields=fields)
    logger.warning('Solicitud de pago %s: Wompi reportó %s con la solicitud en %s.', payout_id, status, payout.status)
    return 'recorded'


def apply_wompi_event(event: dict) -> str:
    """Aplica un evento ya verificado de Pagos a Terceros. Devuelve qué pasó (para pruebas y registros).

    No llama a Wompi ni dispersa nada. Los eventos repetidos no cambian la solicitud.
    """
    data = _as_dict(event.get('data'))
    if event.get('event') == 'transaction.updated':
        item = _as_dict(data.get('transaction'))
        wompi_id, reference = str(item.get('payoutId') or ''), ''
    elif event.get('event') == 'payout.updated':
        item = _as_dict(data.get('payout'))
        wompi_id, reference = str(item.get('id') or ''), str(item.get('reference') or '')
    else:
        return 'ignored'

    status = str(item.get('status') or '')
    outcome = _wompi_outcome(status)
    if outcome is None:
        return 'ignored'
    refund = services.find_refund_dispersion(wompi_id, reference)
    if refund is not None:
        return _apply_refund_event(refund, item, status, outcome)
    found = _find_by_wompi(wompi_id, reference)
    if found is None:
        logger.warning('Pagos a Terceros: evento %s con un lote que no conocemos (%s).', event.get('event'), status)
        return 'unknown'
    if str(item.get('amountInCents')) != str(found.tutor_amount * 100):
        logger.error('Solicitud de pago %s: el monto del evento no coincide con lo dispersado. Se ignora.', found.pk)
        return 'amount_mismatch'
    failure = _failure_text(_as_dict(item.get('failureReason')), status) if outcome == 'FAILED' else ''
    return _apply_wompi_verdict(found.pk, wompi_id, status, outcome, failure)


def _apply_refund_event(payment, item: dict, status: str, outcome: str) -> str:
    """Veredicto de una devolución enviada por Pagos a Terceros (la lleva `payments.services`)."""
    if str(item.get('amountInCents')) != str(payment.amount_in_cents):
        logger.error('Devolución del pago %s: el monto del evento no coincide. Se ignora.', payment.pk)
        return 'amount_mismatch'
    failure = _failure_text(_as_dict(item.get('failureReason')), status) if outcome == 'FAILED' else ''
    return services.apply_refund_verdict(payment.pk, outcome, failure)


def _target(payout: PayoutRequest) -> dict:
    return {'target_type': 'payout', 'target_id': payout.pk,
            'target_label': f'Tutoría {payout.session_id} de {payout.tutor.full_name}'}


# ---------- Vistas por rol (la API las sirve) ----------

def _payout_data(payout: PayoutRequest) -> dict:
    return {
        'id': str(payout.pk), 'status': payout.status, 'status_label': payout.get_status_display(),
        'amount': payout.amount, 'tutor_amount': payout.tutor_amount, 'currency': 'COP', 'summary': payout.summary,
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
        # Solo para el administrador: por qué no salió el envío automático por Wompi (vacío si salió o no se intentó).
        'dispersion_error': payout.dispersion_error,
    }
