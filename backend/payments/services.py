"""Reglas de pago de una tutoría: quién paga, cuánto, qué dice Wompi y cuándo se reembolsa.

El aprendiz paga el precio publicado (`Post.price`, en pesos). El cupo no se aparta mientras se paga:
un checkout no agenda nada. Solo cuando Wompi aprueba el pago al 100% se confirma el cupo, revisando
capacidad y horario en ese momento (`tutoring.services.confirm_paid_seat`). Si ya no se puede confirmar,
el pago queda \"por reembolsar\" y lo devuelve el administrador. Si la persona abandona Wompi, no queda nada
que limpiar: el pago pendiente no ocupa cupo.

La devolución la decide y la hace la administración por fuera de la plataforma (panel de Wompi o transferencia), y
la marca en el panel de reembolsos. El sistema nunca llama a Wompi para devolver dinero. Wompi confirma cada pago (webhook).
"""
import logging
import re
import uuid
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status

from accounts import audit
from accounts.models import Account, AdminAuditLog
from config.errors import DomainError
from tutoring import services as tutoring_services
from tutoring import signals
from tutoring.models import Post, PostResponse, SessionParticipant, TutoringSession

from . import wompi
from .models import Payment

log = logging.getLogger(__name__)
P = Payment.Status
R = Payment.Refund
FINAL = {P.APPROVED, P.DECLINED, P.VOIDED, P.ERROR}
# Cuánto se reutiliza un checkout abierto y sin resultado antes de abrir otro. Solo evita cobros de más;
# no aparta ningún cupo.
CHECKOUT_TTL = timedelta(minutes=30)


def _require_wompi() -> None:
    if not wompi.is_configured():
        raise DomainError('PAYMENTS_DISABLED', 'Los pagos en línea no están disponibles por ahora.',
                          status.HTTP_503_SERVICE_UNAVAILABLE)


def _learner_session(payer: Account, session_id: int) -> TutoringSession:
    session = TutoringSession.objects.select_related('post').get(pk=session_id)
    is_learner = session.participants.filter(account=payer, role=SessionParticipant.Role.LEARNER).exists()
    if not is_learner:
        raise DomainError('FORBIDDEN', 'Solo quien toma la tutoría la paga.', status.HTTP_403_FORBIDDEN)
    return session


def _payer_payments_for_post(post: Post, payer: Account):
    """Pagos de esta persona en una publicación: los del cupo que pagó y los de la tutoría ya agendada."""
    return Payment.objects.filter(payer=payer).filter(Q(post=post) | Q(response__post=post) | Q(session__post=post))


def paid_payment(session: TutoringSession, payer: Account) -> Payment | None:
    """Pago aprobado y vigente (sin reembolso) de esta persona en esta tutoría."""
    return Payment.objects.filter(session=session, payer=payer, status=P.APPROVED, refund_status=R.NONE).first()


# ---------- Checkout ----------

def create_checkout(payer: Account, session_id: int) -> dict:
    """Pago de una tutoría ya agendada (datos anteriores al cobro obligatorio o sin pago todavía)."""
    _require_wompi()
    session = _learner_session(payer, session_id)
    # Antes de abrir otro checkout, se le pregunta a Wompi por los intentos pendientes: si uno ya se
    # aprobó y el webhook no llegó, no se cobra dos veces. Va fuera de la transacción (es una llamada HTTP).
    sync_pending(Payment.objects.filter(session=session, payer=payer, status=P.PENDING))
    return _open_session_checkout(payer, session_id)


def create_offer_checkout(payer: Account, post_id: int) -> dict:
    """Checkout para tomar un cupo de una oferta con precio. No aparta el cupo."""
    _require_wompi()
    post = get_object_or_404(Post, pk=post_id)
    if post.type != Post.Type.OFFER:
        raise DomainError('STATE', 'Esta publicación no es una clase con cupo.')
    if post.author_id == payer.pk:
        raise DomainError('OWN_POST', 'Es tu publicación.')
    if post.price <= 0:
        raise DomainError('FREE', 'Esta tutoría no tiene costo.')
    sync_pending(_payer_payments_for_post(post, payer).filter(status=P.PENDING))
    return _open_checkout(payer, post.pk, None)


def create_request_checkout(payer: Account, response_id: int) -> dict:
    """Checkout para pagar una solicitud con el tutor elegido (o aceptado, en una solicitud directa).

    Quien paga es quien pidió la tutoría. Pagar confirma la elección de ese tutor.
    """
    _require_wompi()
    response = get_object_or_404(PostResponse.objects.select_related('post'), pk=response_id)
    post = response.post
    if post.author_id != payer.pk:
        raise DomainError('FORBIDDEN', 'Solo quien pidió la tutoría la paga.', status.HTTP_403_FORBIDDEN)
    if post.type != Post.Type.REQUEST:
        raise DomainError('STATE', 'Esta postulación no es una solicitud.')
    if post.price <= 0:
        raise DomainError('FREE', 'Esta tutoría no tiene costo.')
    sync_pending(Payment.objects.filter(response=response, payer=payer, status=P.PENDING))
    return _open_checkout(payer, post.pk, response.pk)


@transaction.atomic
def _open_checkout(payer: Account, post_id: int, response_id: int | None) -> dict:
    """Abre (o reutiliza) el intento de pago de un cupo. No crea postulación ni tutoría."""
    post = Post.objects.select_for_update().get(pk=post_id)
    response = PostResponse.objects.get(pk=response_id) if response_id is not None else None
    blocker = tutoring_services.seat_blocker(post, payer, response)
    if blocker is not None:
        raise blocker
    fresh = timezone.now() - CHECKOUT_TTL
    payment = Payment.objects.filter(post=post, response=response, payer=payer, status=P.PENDING,
                                     session__isnull=True, created_at__gte=fresh).first()
    if payment is None:
        # Wompi no deja reutilizar una referencia ya usada: cada intento nuevo lleva la suya.
        reference = f'IH{post.pk}-{payer.pk}-{uuid.uuid4().hex[:10]}'
        payment = Payment.objects.create(post=post, response=response, payer=payer, reference=reference,
                                         amount_in_cents=post.price * 100)
    return _checkout_payload(payment)


def _checkout_payload(payment: Payment) -> dict:
    return {
        'payment_id': str(payment.pk), 'reference': payment.reference, 'amount': payment.amount,
        'currency': payment.currency,
        'checkout_url': wompi.checkout_url(reference=payment.reference, amount_in_cents=payment.amount_in_cents,
                                           redirect_url=settings.WOMPI_REDIRECT_URL),
    }


@transaction.atomic
def _open_session_checkout(payer: Account, session_id: int) -> dict:
    # Se bloquea la tutoría: dos clics simultáneos esperan aquí y el segundo reutiliza el pago del primero.
    session = TutoringSession.objects.select_for_update().select_related('post').get(pk=session_id)
    if session.status != TutoringSession.Status.SCHEDULED:
        raise DomainError('STATE', 'Solo se pagan tutorías programadas.')
    price = session.post.price
    if price <= 0:
        raise DomainError('FREE', 'Esta tutoría no tiene costo.')
    if paid_payment(session, payer):
        raise DomainError('ALREADY_PAID', 'Ya pagaste esta tutoría.', status.HTTP_409_CONFLICT)
    fresh = timezone.now() - CHECKOUT_TTL
    payment = Payment.objects.filter(session=session, payer=payer, status=P.PENDING, created_at__gte=fresh).first()
    if payment is None:
        reference = f'IH{session.pk}-{payer.pk}-{uuid.uuid4().hex[:10]}'
        payment = Payment.objects.create(session=session, post=session.post, payer=payer, reference=reference,
                                         amount_in_cents=price * 100)
    return _checkout_payload(payment)


# ---------- Estado de pago ----------

def my_status(session: TutoringSession, payer: Account) -> str:
    """Estado para el aprendiz de una tutoría ya agendada: NOT_PAID, PENDING, PAID, DECLINED, REFUND_PENDING o REFUNDED."""
    return _status_of(Payment.objects.filter(session=session, payer=payer))


def my_status_for_post(post: Post, payer: Account) -> str:
    """Estado de pago de una persona en una publicación, antes de tener cupo.

    Un pago pendiente no cuenta: sin cupo confirmado, quien pagó vuelve a ver el estado inicial
    (NOT_PAID). Un pago aprobado sin cupo queda como REFUND_PENDING.
    """
    state = _status_of(_payer_payments_for_post(post, payer))
    return 'NOT_PAID' if state == 'PENDING' else state


def _status_of(payments) -> str:
    latest = payments.order_by('-id')
    paid = (latest.filter(status=P.APPROVED, refund_status=R.NONE).first()  # el cobro vigente manda sobre un duplicado
            or latest.filter(status=P.APPROVED).first() or latest.filter(status=P.VOIDED).first())
    if paid:
        if paid.refund_status == R.REFUNDED or paid.status == P.VOIDED:
            return 'REFUNDED'
        if paid.refund_status in (R.PENDING, R.PROCESSING):
            return 'REFUND_PENDING'
        return 'PAID'
    last = latest.first()
    if last is None:
        return 'NOT_PAID'
    return {P.PENDING: 'PENDING', P.DECLINED: 'DECLINED', P.ERROR: 'DECLINED'}.get(last.status, 'NOT_PAID')


def post_payments_data(post: Post, user: Account) -> dict:
    """Estado de pago de una publicación visto por quien paga. Sirve antes y después de confirmar el cupo."""
    session = TutoringSession.objects.filter(post=post, participants__account=user,
                                             participants__role=SessionParticipant.Role.LEARNER).first()
    return {'post_id': str(post.pk), 'price': post.price, 'currency': 'COP',
            'my_status': my_status_for_post(post, user),
            'session_id': str(session.pk) if session is not None else None}


# ---------- Webhook ----------

@transaction.atomic
def apply_transaction_event(transaction_data: dict) -> Payment | None:
    """Aplica el estado que Wompi reporta. Ignora lo que no reconoce o no cuadra (monto, moneda).

    Un pago aprobado confirma el cupo solo si todavía se puede (ver `tutoring.services.confirm_paid_seat`).
    Si no se puede, el pago queda \"por reembolsar\" para que lo revise el administrador.
    """
    reference = transaction_data.get('reference', '')
    # Orden de bloqueo: primero la publicación (como en tutoring) y después el pago.
    post_id = Payment.objects.filter(reference=reference).values_list('post_id', flat=True).first()
    if post_id is not None:
        Post.objects.select_for_update().filter(pk=post_id).first()
    payment = Payment.objects.select_for_update().filter(reference=reference).first()
    if payment is None:
        log.warning('Wompi: evento con referencia desconocida')
        return None
    if (transaction_data.get('amount_in_cents') != payment.amount_in_cents
            or transaction_data.get('currency') != payment.currency):
        log.warning('Wompi: el monto o la moneda del evento no coinciden con el pago %s', payment.pk)
        return None
    new = transaction_data.get('status')
    if new not in P.values or new == payment.status:
        return payment
    if payment.status in FINAL and not (payment.status == P.APPROVED and new == P.VOIDED):
        return payment  # un estado final no cambia, salvo anular un pago aprobado
    payment.status = new
    payment.wompi_transaction_id = str(transaction_data.get('id', payment.wompi_transaction_id))
    payment.payment_method = str(transaction_data.get('payment_method_type', payment.payment_method))[:30]
    if new == P.APPROVED:
        payment.paid_at = timezone.now()
        refund_now = True
        if payment.session_id is None and payment.post_id is not None:
            confirmed = tutoring_services.confirm_paid_seat(payment.post_id, payment.payer_id, payment.response_id)
            if confirmed is not None:
                payment.response, payment.session = confirmed
        if payment.session_id is not None:
            # Se bloquean los pagos de esta persona en esta tutoría para que dos aprobaciones simultáneas no pasen ambas.
            siblings = list(Payment.objects.select_for_update().filter(session_id=payment.session_id,
                                                                       payer_id=payment.payer_id))
            duplicate = any(o.pk != payment.pk and o.status == P.APPROVED and o.refund_status == R.NONE for o in siblings)
            refund_now = duplicate or payment.session.status == TutoringSession.Status.CANCELLED
        if refund_now:
            # Sin cupo confirmado (cupo lleno, horario cruzado, publicación cerrada), segundo cobro o cancelada:
            # queda aprobado y pendiente de revisión.
            payment.refund_status = R.PENDING
    if new == P.VOIDED and payment.refund_status != R.REFUNDED:
        payment.refund_status, payment.refunded_at = R.REFUNDED, timezone.now()  # Wompi anuló el cobro
    payment.save()
    if new == P.APPROVED and payment.session_id is None and payment.refund_status == R.PENDING and payment.post_id:
        # Issue #93, punto 4: el pago llegó cuando ya no se podía confirmar el cupo (cerró la inscripción, la clase
        # empezó o se canceló). Quien pagó lo sabe y el administrador lo devuelve a mano.
        signals.paid_seat_refund_pending.send(sender=Payment, payment_id=payment.pk, account_id=payment.payer_id,
                                              post_id=payment.post_id)
    return payment


# ---------- Confirmación contra Wompi ----------

def sync_payment(payment_id: int) -> Payment | None:
    """Le pregunta a Wompi cómo quedó un pago pendiente y aplica la respuesta (la misma ruta que el webhook).

    Sirve cuando el webhook se perdió o tardó. Si Wompi no responde, el pago queda como estaba.
    """
    payment = Payment.objects.filter(pk=payment_id).first()
    if payment is None or payment.status != P.PENDING:
        return payment
    try:
        if payment.wompi_transaction_id:
            tx = wompi.fetch_transaction(payment.wompi_transaction_id)
        else:
            found = wompi.find_transactions(payment.reference)
            tx = found[0] if found else None
    except wompi.WompiError as e:
        log.warning('Wompi: no se pudo consultar el pago %s (%s)', payment.pk, e)
        return payment
    if tx is None or tx.get('reference') != payment.reference:
        return payment
    return apply_transaction_event(tx) or payment


def sync_pending(payments) -> int:
    """Sincroniza pagos pendientes. Devuelve cuántos dejaron de estar pendientes."""
    if not wompi.is_configured():
        return 0
    changed = 0
    for pk in list(payments.filter(status=P.PENDING).values_list('pk', flat=True)):
        result = sync_payment(pk)
        changed += bool(result and result.status != P.PENDING)
    return changed


def _check_transaction_return(mine, transaction_id: str) -> None:
    """Consulta la transacción de regreso y la aplica solo si es de un pago de esta persona."""
    try:
        tx = wompi.fetch_transaction(transaction_id)
    except wompi.WompiError as e:
        log.warning('Wompi: no se pudo consultar la transacción de regreso (%s)', e)
        return
    if mine.filter(reference=tx.get('reference', '')).exists():
        apply_transaction_event(tx)


def confirm_return(payer: Account, session_id: int, transaction_id: str = '') -> TutoringSession:
    """Al volver del checkout de una tutoría agendada: se confirma con Wompi, sin confiar en el navegador.

    `transaction_id` es el `id` que Wompi agrega a la URL de regreso. Solo se usa para consultar a Wompi
    y solo vale si esa transacción pertenece a un pago de esta misma persona y tutoría.
    """
    session = _learner_session(payer, session_id)
    if wompi.is_configured():
        mine = Payment.objects.filter(session=session, payer=payer)
        if transaction_id:
            _check_transaction_return(mine, transaction_id)
        sync_pending(mine)
    return session


def confirm_post_return(payer: Account, post_id: int, transaction_id: str = '') -> dict:
    """Al volver del checkout de un cupo (oferta o solicitud). Igual que `confirm_return`, sobre la publicación."""
    post = get_object_or_404(Post, pk=post_id)
    if wompi.is_configured():
        mine = _payer_payments_for_post(post, payer)
        if transaction_id:
            _check_transaction_return(mine, transaction_id)
        sync_pending(mine)
    return post_payments_data(post, payer)


# ---------- Reembolsos ----------
# Ningún evento del sistema llama a Wompi para devolver dinero. Cancelar, entregar un cupo, un pago duplicado,
# uno tardío o una confirmación que ya no cabe solo dejan el pago como "por reembolsar". La administración
# devuelve el dinero por fuera de la plataforma (panel de Wompi o transferencia) y lo marca con
# `mark_refunded_manually`. Desde el 14 dic 2026 el sistema no llama a la API de Reembolsos ni a Pagos a Terceros
# para devolver. Pagos a Terceros sigue para los desembolsos a tutores (`payments/payouts.py`).

def mark_for_refund(payments) -> list[int]:
    """Deja en "por reembolsar" los pagos aprobados que aún no se devuelven. No llama a Wompi."""
    ids = list(payments.filter(status=P.APPROVED, refund_status=R.NONE).values_list('pk', flat=True))
    if ids:
        Payment.objects.filter(pk__in=ids).update(refund_status=R.PENDING)
    return ids


def refund_for_sessions(session_ids: list[int]) -> list[int]:
    return mark_for_refund(Payment.objects.filter(session_id__in=session_ids))


def refund_for_seat(account_id: int, response_ids: list[int], session_id: int | None) -> list[int]:
    """Pagos de una persona que entregó su cupo: los de sus postulaciones y los de la tutoría. Solo los suyos."""
    scope = Q(response_id__in=response_ids)
    if session_id is not None:
        scope |= Q(session_id=session_id)
    return mark_for_refund(Payment.objects.filter(payer_id=account_id).filter(scope))


REFUND_VERDICT_CONFIRMED, REFUND_VERDICT_FAILED = 'CONFIRMED', 'FAILED'
# Devoluciones enviadas por Pagos a Terceros antes del 14 dic 2026: `ih-refund-<id del pago>-nequi` o `-breb`.
REFUND_REFERENCE = re.compile(r'^ih-refund-(\d+)-(?:nequi|breb)$')
ALREADY_REFUNDED = 'Este pago ya está devuelto. No se vuelve a devolver.'


def _lock_payment(payment_id: int) -> Payment:
    return Payment.objects.select_for_update().select_related('payer').get(pk=payment_id)


# ---------- Veredicto de Wompi sobre una devolución enviada antes del 14 dic (webhook) ----------

def find_refund_dispersion(wompi_id: str, reference: str) -> Payment | None:
    """Pago cuya devolución por Pagos a Terceros corresponde al evento: por id del lote o por la referencia."""
    sent = Payment.objects.filter(refund_dispersion_attempted_at__isnull=False)
    if wompi_id:
        found = sent.filter(refund_id=wompi_id).first()
        if found is not None:
            return found
    match = REFUND_REFERENCE.match(reference or '')
    return sent.filter(pk=int(match.group(1))).first() if match else None


@transaction.atomic
def apply_refund_verdict(payment_id: int, outcome: str, failure: str = '') -> str:
    """Guarda el veredicto final de Wompi. Gana el primer veredicto y un repetido no cambia nada.

    REFUNDED es terminal: si el administrador ya marcó el pago como devuelto, un fallo tardío de Wompi no lo
    reabre (eso llevaría a devolverlo dos veces). Solo queda registrado y en el log para revisión.
    """
    payment = _lock_payment(payment_id)
    if payment.refund_verdict == outcome:
        return 'duplicate'
    if payment.refund_verdict:
        log.error('Devolución del pago %s: Wompi cambió de %s a %s. Se conserva el primero.',
                  payment_id, payment.refund_verdict, outcome)
        return 'conflict'
    payment.refund_verdict = outcome
    if outcome == REFUND_VERDICT_CONFIRMED:
        if payment.refund_status in (R.PENDING, R.PROCESSING):
            payment.refund_status, payment.refunded_at = R.REFUNDED, timezone.now()
        payment.refund_error = ''
        result = 'confirmed'
    elif payment.refund_status == R.REFUNDED:
        log.error('Devolución del pago %s: Wompi reportó fallo después de marcarla devuelta. No se reabre: '
                  'revisar en Wompi. Motivo: %s', payment_id, wompi.redact(failure))
        result = 'kept_refunded'
    else:
        payment.refund_status, payment.refunded_at = R.PENDING, None
        payment.refund_error = wompi.redact(failure)[:Payment._meta.get_field('refund_error').max_length]
        log.warning('Devolución del pago %s: Wompi reportó fallo. Vuelve a pendiente.', payment_id)
        result = 'reopened'
    payment.save(update_fields=['refund_verdict', 'refund_status', 'refunded_at', 'refund_error'])
    return result


# ---------- Devolución manual (la hace la administración fuera de la plataforma) ----------

@transaction.atomic
def mark_refunded_manually(admin: Account, payment_id: int) -> Payment:
    """El administrador devolvió el dinero por fuera (panel de Wompi o transferencia). No llama a Wompi.

    Pasa de pendiente o en curso a devuelto, una sola vez. Devuelto es terminal: una segunda marca responde
    conflicto. El candado de una devolución anterior por Pagos a Terceros no lo bloquea: la administración
    marca después de revisar el panel de Wompi.
    """
    payment = _lock_payment(payment_id)
    if payment.refund_status == R.REFUNDED:
        raise DomainError('ALREADY_REFUNDED', ALREADY_REFUNDED, status.HTTP_409_CONFLICT)
    if payment.refund_status not in (R.PENDING, R.PROCESSING):
        raise DomainError('STATE', 'Este pago no tiene un reembolso pendiente.')
    payment.refund_status, payment.refunded_at, payment.refund_error = R.REFUNDED, timezone.now(), ''
    payment.save(update_fields=['refund_status', 'refunded_at', 'refund_error'])
    audit.record(admin, AdminAuditLog.Action.REFUND_MARKED, target_type='payment', target_id=payment.pk,
                 target_label=f'{payment.reference} ({payment.payer.full_name})',
                 detail=f'{payment.amount} {payment.currency}')
    return payment
