"""Reglas de pago de una tutoría: quién paga, cuánto, qué dice Wompi y cuándo se reembolsa.

El aprendiz paga el precio publicado (`Post.price`, en pesos). Si la tutoría se cancela o el aprendiz
entrega su cupo, el pago aprobado se reembolsa completo. Wompi es quien confirma cada pago (webhook).
"""
import logging
import uuid
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from rest_framework import status

from accounts import audit
from accounts.models import Account, AdminAuditLog
from config.errors import DomainError
from tutoring.models import SessionParticipant, TutoringSession

from . import wompi
from .models import Payment

log = logging.getLogger(__name__)
P = Payment.Status
R = Payment.Refund
FINAL = {P.APPROVED, P.DECLINED, P.VOIDED, P.ERROR}
# Cuánto se reutiliza un checkout abierto y sin resultado antes de crear otro intento.
CHECKOUT_TTL = timedelta(minutes=30)


def _learner_session(payer: Account, session_id: int) -> TutoringSession:
    session = TutoringSession.objects.select_related('post').get(pk=session_id)
    is_learner = session.participants.filter(account=payer, role=SessionParticipant.Role.LEARNER).exists()
    if not is_learner:
        raise DomainError('FORBIDDEN', 'Solo quien toma la tutoría la paga.', status.HTTP_403_FORBIDDEN)
    return session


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
    latest = Payment.objects.filter(session=session, payer=payer).order_by('-id')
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
    """Aplica el estado que Wompi reporta. Ignora lo que no reconoce o no cuadra (monto, moneda)."""
    payment = Payment.objects.select_for_update().filter(reference=transaction_data.get('reference', '')).first()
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
        # Se bloquean los pagos de esta persona en esta tutoría para que dos aprobaciones simultáneas no pasen ambas.
        siblings = list(Payment.objects.select_for_update().filter(session_id=payment.session_id, payer_id=payment.payer_id))
        duplicate = any(o.pk != payment.pk and o.status == P.APPROVED and o.refund_status == R.NONE for o in siblings)
        if duplicate or payment.session.status == TutoringSession.Status.CANCELLED:
            # Segundo cobro (o pagó mientras cancelaban): queda aprobado pero ya "por reembolsar".
            payment.refund_status, refund_now = R.PENDING, True
    if new == P.VOIDED and payment.refund_status != R.REFUNDED:
        payment.refund_status, payment.refunded_at = R.REFUNDED, timezone.now()  # Wompi anuló el cobro
    payment.save()
    if refund_now:
        transaction.on_commit(lambda pk=payment.pk: attempt_refund(pk))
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


# ---------- Reembolsos ----------

def mark_for_refund(payments) -> list[int]:
    """Deja en "por reembolsar" los pagos aprobados que aún no se devuelven y agenda el intento con Wompi."""
    ids = list(payments.filter(status=P.APPROVED, refund_status=R.NONE).values_list('pk', flat=True))
    if ids:
        Payment.objects.filter(pk__in=ids).update(refund_status=R.PENDING)
        for pk in ids:
            transaction.on_commit(lambda pk=pk: attempt_refund(pk))
    return ids


def refund_for_sessions(session_ids: list[int]) -> list[int]:
    return mark_for_refund(Payment.objects.filter(session_id__in=session_ids))


def refund_for_learner(session_id: int, account_id: int) -> list[int]:
    return mark_for_refund(Payment.objects.filter(session_id=session_id, payer_id=account_id))


def attempt_refund(payment_id: int) -> Payment:
    """Pide el reembolso a Wompi. Si no se puede, queda "por reembolsar" con el motivo para reintentar o hacerlo a mano."""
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
