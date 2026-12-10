"""Reglas de pago de una tutoría: quién paga, cuánto, qué dice Wompi y cuándo se reembolsa.

El aprendiz paga el precio publicado (`Post.price`, en pesos). Si la tutoría se cancela o el aprendiz
entrega su cupo, el pago aprobado queda "por reembolsar". La devolución la decide y la ejecuta el
administrador desde el panel de reembolsos: el sistema nunca llama a Wompi para devolver dinero por su cuenta.
Wompi es quien confirma cada pago (webhook).
"""
import logging
import uuid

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
from tutoring.models import Post, PostResponse, SessionParticipant, TutoringSession

from . import wompi
from .models import Payment

log = logging.getLogger(__name__)
P = Payment.Status
R = Payment.Refund
FINAL = {P.APPROVED, P.DECLINED, P.VOIDED, P.ERROR}
# Cuánto se reutiliza un checkout abierto y sin resultado antes de crear otro intento. Es el mismo plazo
# con el que se aparta un cupo mientras se paga (tutoring.services.RESERVATION_TTL).
CHECKOUT_TTL = tutoring_services.RESERVATION_TTL
AWAITING = PostResponse.Status.AWAITING_PAYMENT


def _learner_session(payer: Account, session_id: int) -> TutoringSession:
    session = TutoringSession.objects.select_related('post').get(pk=session_id)
    is_learner = session.participants.filter(account=payer, role=SessionParticipant.Role.LEARNER).exists()
    if not is_learner:
        raise DomainError('FORBIDDEN', 'Solo quien toma la tutoría la paga.', status.HTTP_403_FORBIDDEN)
    return session


def reservation_learner_id(response: PostResponse) -> int:
    """Quien paga: en una oferta, quien tomó el cupo; en una solicitud, quien la pidió."""
    return response.responder_id if response.post.type == Post.Type.OFFER else response.post.author_id


def _reservation_for_payer(payer: Account, response_id: int) -> PostResponse:
    response = get_object_or_404(PostResponse.objects.select_related('post'), pk=response_id)
    if reservation_learner_id(response) != payer.pk:
        raise DomainError('FORBIDDEN', 'Solo quien toma la tutoría la paga.', status.HTTP_403_FORBIDDEN)
    return response


def _payer_payments_for_post(post: Post, payer: Account):
    """Pagos de esta persona en una publicación: los de sus reservas y los de la tutoría ya agendada."""
    return Payment.objects.filter(payer=payer).filter(Q(response__post=post) | Q(session__post=post))


def paid_payment(session: TutoringSession, payer: Account) -> Payment | None:
    """Pago aprobado y vigente (sin reembolso) de esta persona en esta tutoría."""
    return Payment.objects.filter(session=session, payer=payer, status=P.APPROVED, refund_status=R.NONE).first()


def create_checkout(payer: Account, session_id: int) -> dict:
    """Prepara el pago: devuelve la URL del checkout de Wompi, reutilizando el que siga vigente."""
    if not wompi.is_configured():
        raise DomainError('PAYMENTS_DISABLED', 'Los pagos en línea no están disponibles por ahora.',
                          status.HTTP_503_SERVICE_UNAVAILABLE)
    session = _learner_session(payer, session_id)
    # Antes de abrir otro checkout, se le pregunta a Wompi por los intentos pendientes: si uno ya se
    # aprobó y el webhook no llegó, no se cobra dos veces. Va fuera de la transacción (es una llamada HTTP).
    sync_pending(Payment.objects.filter(session=session, payer=payer, status=P.PENDING))
    return _open_checkout(payer, session_id)


def create_reservation_checkout(payer: Account, response_id: int) -> dict:
    """Checkout de una reserva (cupo apartado mientras se paga). Misma regla de un solo cobro vigente."""
    if not wompi.is_configured():
        raise DomainError('PAYMENTS_DISABLED', 'Los pagos en línea no están disponibles por ahora.',
                          status.HTTP_503_SERVICE_UNAVAILABLE)
    response = _reservation_for_payer(payer, response_id)
    _ensure_reservation_open(response)
    # Antes de abrir otro cobro se pregunta a Wompi por los intentos pendientes (igual que en una tutoría).
    sync_pending(Payment.objects.filter(response=response, payer=payer, status=P.PENDING))
    return _open_reservation_checkout(payer, response_id)


def _ensure_reservation_open(response: PostResponse) -> None:
    if response.status != AWAITING or response.payment_due_at is None or response.payment_due_at <= timezone.now():
        raise DomainError('RESERVATION_EXPIRED',
                          'La reserva ya no está vigente: venció o la tutoría ya se confirmó o se cerró.',
                          status.HTTP_409_CONFLICT)


@transaction.atomic
def _open_reservation_checkout(payer: Account, response_id: int) -> dict:
    response = PostResponse.objects.select_for_update().select_related('post').get(pk=response_id)
    _ensure_reservation_open(response)
    price = response.post.price
    if price <= 0:
        raise DomainError('FREE', 'Esta tutoría no tiene costo.')
    fresh = timezone.now() - CHECKOUT_TTL
    payment = Payment.objects.filter(response=response, payer=payer, status=P.PENDING, created_at__gte=fresh).first()
    if payment is None:
        reference = f'IH{response.post_id}-{payer.pk}-{uuid.uuid4().hex[:10]}'
        payment = Payment.objects.create(response=response, payer=payer, reference=reference,
                                         amount_in_cents=price * 100)
    return _checkout_payload(payment)


def _checkout_payload(payment: Payment) -> dict:
    return {
        'payment_id': str(payment.pk), 'reference': payment.reference, 'amount': payment.amount,
        'currency': payment.currency,
        'checkout_url': wompi.checkout_url(reference=payment.reference, amount_in_cents=payment.amount_in_cents,
                                           redirect_url=settings.WOMPI_REDIRECT_URL),
    }


@transaction.atomic
def _open_checkout(payer: Account, session_id: int) -> dict:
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
        # Wompi no deja reutilizar una referencia ya usada: cada intento nuevo lleva la suya.
        reference = f'IH{session.pk}-{payer.pk}-{uuid.uuid4().hex[:10]}'
        payment = Payment.objects.create(session=session, payer=payer, reference=reference,
                                         amount_in_cents=price * 100)
    return _checkout_payload(payment)


def my_status(session: TutoringSession, payer: Account) -> str:
    """Estado para el aprendiz: NOT_PAID, PENDING, PAID, DECLINED, REFUND_PENDING o REFUNDED."""
    return _status_of(Payment.objects.filter(session=session, payer=payer))


def my_status_for_post(post: Post, payer: Account) -> str:
    """Mismo estado que `my_status`, pero sirve antes de que exista tutoría (reserva sin pagar)."""
    return _status_of(_payer_payments_for_post(post, payer))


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


# ---------- Webhook ----------

@transaction.atomic
def apply_transaction_event(transaction_data: dict) -> Payment | None:
    """Aplica el estado que Wompi reporta. Ignora lo que no reconoce o no cuadra (monto, moneda).

    Un pago aprobado de una reserva confirma el cupo (ver tutoring). Si el cupo ya no se puede confirmar,
    el pago queda "por reembolsar" para que lo revise el administrador. Un pago rechazado o con error
    libera la reserva si no hay otro intento.
    """
    reference = transaction_data.get('reference', '')
    # Orden de bloqueo: primero la publicación (como en tutoring) y después el pago.
    post_id = Payment.objects.filter(reference=reference).values_list('response__post_id', flat=True).first()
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
    refund_now = False
    if new == P.APPROVED:
        payment.paid_at = timezone.now()
        if payment.response_id is not None:
            # Pago de una reserva: el cupo se confirma aquí. Si no se puede, `session` queda vacía y se reembolsa.
            session = tutoring_services.confirm_paid_reservation(payment.response_id, payment.payer_id)
            payment.session = session
        refund_now = payment.session_id is None
        if payment.session_id is not None:
            # Se bloquean los pagos de esta persona en esta tutoría para que dos aprobaciones simultáneas no pasen ambas.
            siblings = list(Payment.objects.select_for_update().filter(session_id=payment.session_id,
                                                                       payer_id=payment.payer_id))
            duplicate = any(o.pk != payment.pk and o.status == P.APPROVED and o.refund_status == R.NONE for o in siblings)
            refund_now = duplicate or payment.session.status == TutoringSession.Status.CANCELLED
        if refund_now:
            # Segundo cobro, cupo perdido o pagó mientras cancelaban: queda aprobado y pendiente de revisión.
            payment.refund_status = R.PENDING
    if new == P.VOIDED and payment.refund_status != R.REFUNDED:
        payment.refund_status, payment.refunded_at = R.REFUNDED, timezone.now()  # Wompi anuló el cobro
    payment.save()
    if new in (P.DECLINED, P.ERROR) and payment.response_id is not None:
        others_pending = Payment.objects.filter(response_id=payment.response_id, status=P.PENDING).exclude(pk=payment.pk)
        if not others_pending.exists():
            tutoring_services.release_if_unpaid(payment.response_id)
    return payment


def reservation_payments_data(response: PostResponse, user: Account) -> dict:
    """Estado de pago de una reserva para quien la paga. Sirve también después de confirmada la tutoría."""
    post = response.post
    data = {'response_id': str(response.pk), 'status': response.status, 'price': post.price,
            'currency': 'COP', 'payment_due_at': response.payment_due_at,
            'my_status': my_status_for_post(post, user)}
    return data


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


def confirm_return(payer: Account, session_id: int, transaction_id: str = '') -> TutoringSession:
    """Al volver del checkout: se confirma con Wompi, sin confiar en lo que diga el navegador.

    `transaction_id` es el `id` que Wompi agrega a la URL de regreso. Solo se usa para consultar a Wompi
    y solo vale si esa transacción pertenece a un pago de esta misma persona y tutoría.
    """
    session = _learner_session(payer, session_id)
    if wompi.is_configured():
        mine = Payment.objects.filter(session=session, payer=payer)
        if transaction_id:
            try:
                tx = wompi.fetch_transaction(transaction_id)
            except wompi.WompiError as e:
                log.warning('Wompi: no se pudo consultar la transacción de regreso (%s)', e)
            else:
                if mine.filter(reference=tx.get('reference', '')).exists():
                    apply_transaction_event(tx)
        sync_pending(mine)
    return session


def confirm_reservation_return(payer: Account, response_id: int, transaction_id: str = '') -> dict:
    """Al volver del checkout de una reserva: igual que `confirm_return`, pero sobre la reserva."""
    response = _reservation_for_payer(payer, response_id)
    if wompi.is_configured():
        mine = _payer_payments_for_post(response.post, payer)
        if transaction_id:
            try:
                tx = wompi.fetch_transaction(transaction_id)
            except wompi.WompiError as e:
                log.warning('Wompi: no se pudo consultar la transacción de regreso (%s)', e)
            else:
                if mine.filter(reference=tx.get('reference', '')).exists():
                    apply_transaction_event(tx)
        sync_pending(mine)
    response.refresh_from_db()
    return reservation_payments_data(response, payer)


# ---------- Reembolsos ----------
# Ningún evento del sistema llama a Wompi para devolver dinero. Cancelar, entregar un cupo, un pago duplicado
# o uno tardío solo dejan el pago como "por reembolsar". El administrador decide cuándo devolver:
# `attempt_refund` (botón "ejecutar con Wompi") o `mark_refunded_manually` (ya se devolvió por fuera).

def mark_for_refund(payments) -> list[int]:
    """Deja en "por reembolsar" los pagos aprobados que aún no se devuelven. No llama a Wompi."""
    ids = list(payments.filter(status=P.APPROVED, refund_status=R.NONE).values_list('pk', flat=True))
    if ids:
        Payment.objects.filter(pk__in=ids).update(refund_status=R.PENDING)
    return ids


def refund_for_sessions(session_ids: list[int]) -> list[int]:
    return mark_for_refund(Payment.objects.filter(session_id__in=session_ids))


def refund_for_seat(account_id: int, response_ids: list[int], session_id: int | None) -> list[int]:
    """Pagos de una persona que entregó su cupo: los de sus reservas y los de la tutoría. Solo los suyos."""
    scope = Q(response_id__in=response_ids)
    if session_id is not None:
        scope |= Q(session_id=session_id)
    return mark_for_refund(Payment.objects.filter(payer_id=account_id).filter(scope))


def attempt_refund(payment_id: int) -> Payment:
    """Pide el reembolso a Wompi. Solo lo llama el administrador desde el panel (no hay llamadas automáticas).

    Si Wompi no responde o rechaza, el pago queda "por reembolsar" con el motivo, para reintentar o marcarlo a mano.
    """
    with transaction.atomic():
        payment = Payment.objects.select_for_update().get(pk=payment_id)
        if payment.refund_status != R.PENDING:
            return payment  # ya en curso, hecho o sin reembolso: no se repite (evitaría devolver dos veces)
        try:
            data = wompi.create_refund(
                transaction_id=payment.wompi_transaction_id, amount_in_cents=payment.amount_in_cents,
                reason='Tutoría cancelada', reference=payment.reference)
        except wompi.WompiError as e:
            payment.refund_error = str(e)[:200]
            payment.save(update_fields=['refund_error'])
            return payment
        payment.refund_id = str(data.get('id', ''))[:60]
        payment.refund_error = ''
        if data.get('status') == 'APPROVED':
            payment.refund_status, payment.refunded_at = R.REFUNDED, timezone.now()
        else:
            payment.refund_status = R.PROCESSING
        payment.save(update_fields=['refund_id', 'refund_error', 'refund_status', 'refunded_at'])
        return payment


@transaction.atomic
def mark_refunded_manually(admin: Account, payment_id: int) -> Payment:
    """El administrador devolvió el dinero por fuera (p. ej. desde el panel de Wompi)."""
    payment = Payment.objects.select_for_update().select_related('payer').get(pk=payment_id)
    if payment.refund_status not in (R.PENDING, R.PROCESSING):
        raise DomainError('STATE', 'Este pago no tiene un reembolso pendiente.')
    payment.refund_status, payment.refunded_at, payment.refund_error = R.REFUNDED, timezone.now(), ''
    payment.save(update_fields=['refund_status', 'refunded_at', 'refund_error'])
    audit.record(admin, AdminAuditLog.Action.REFUND_MARKED, target_type='payment', target_id=payment.pk,
                 target_label=f'{payment.reference} ({payment.payer.full_name})',
                 detail=f'{payment.amount} {payment.currency}')
    return payment
