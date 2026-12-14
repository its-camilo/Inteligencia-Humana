import logging

from django.conf import settings
from django.shortcuts import get_object_or_404
from rest_framework import permissions, serializers, status
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from accounts.permissions import IsPlatformAdmin
from config.errors import DomainError
from tutoring.models import Post, SessionParticipant, TutoringSession

from . import payouts, services, wompi
from .models import Payment

log = logging.getLogger(__name__)


class PaymentSerializer(serializers.ModelSerializer):
    id = serializers.CharField(read_only=True)
    session_id = serializers.CharField()
    payer_id = serializers.CharField()
    amount = serializers.IntegerField(read_only=True)

    class Meta:
        model = Payment
        fields = ['id', 'session_id', 'payer_id', 'amount', 'currency', 'status', 'refund_status',
                  'created_at', 'paid_at', 'refunded_at']


def _int_field(data, name: str, message: str) -> int:
    try:
        return int(data.get(name))
    except (TypeError, ValueError):
        raise DomainError('INVALID', message)


def _given(data, name) -> bool:
    return data.get(name) not in (None, '')


class Checkout(APIView):
    """POST /payments/checkout/ con uno de estos campos:

    - {post_id}: tomar el cupo de una oferta con precio. No aparta el cupo.
    - {response_id}: pagar una solicitud con el tutor elegido (o aceptado, en una solicitud directa).
    - {session_id}: pagar una tutoría ya agendada.

    Devuelve la URL del checkout de Wompi. Nada queda agendado hasta que Wompi aprueba el pago.
    """
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        if _given(request.data, 'post_id'):
            post_id = _int_field(request.data, 'post_id', 'Falta indicar la clase.')
            return Response(services.create_offer_checkout(request.user, post_id), status=status.HTTP_201_CREATED)
        if _given(request.data, 'response_id'):
            response_id = _int_field(request.data, 'response_id', 'Falta indicar la postulación.')
            return Response(services.create_request_checkout(request.user, response_id), status=status.HTTP_201_CREATED)
        session_id = _int_field(request.data, 'session_id', 'Falta indicar la tutoría.')
        return Response(services.create_checkout(request.user, session_id), status=status.HTTP_201_CREATED)


def session_payments_data(session: TutoringSession, user) -> dict:
    """Estado de pago de una tutoría visto por `user` (aprendiz: el suyo; tutor: el de sus aprendices)."""
    me = session.participants.filter(account=user).first()
    if me is None:
        raise DomainError('FORBIDDEN', 'No participas en esta tutoría.', status.HTTP_403_FORBIDDEN)
    payments = Payment.objects.filter(session=session)
    if me.role == SessionParticipant.Role.LEARNER:
        payments = payments.filter(payer=user)
    data = {'session_id': str(session.pk), 'price': session.post.price, 'currency': 'COP',
            'payments': PaymentSerializer(payments, many=True).data}
    if me.role == SessionParticipant.Role.LEARNER:
        data['my_status'] = services.my_status(session, user)
    return data


class SessionPayments(APIView):
    """GET /payments/sessions/<id>/ — estado de pago de una tutoría.

    El aprendiz ve su estado y sus pagos. El tutor ve los pagos de sus aprendices (sin datos de contacto).
    """
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk):
        session = TutoringSession.objects.select_related('post').get(pk=pk)
        return Response(session_payments_data(session, request.user))


class ConfirmReturn(APIView):
    """POST /payments/confirm/ {post_id | session_id, transaction_id?} — al volver del checkout, confirma con Wompi.

    Devuelve el estado de pago de quien paga. Es la "segunda confirmación": no depende de que el webhook
    haya llegado ni de lo que diga la URL de regreso.
    """
    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'payments_confirm'

    def post(self, request):
        transaction_id = request.data.get('transaction_id') or ''
        if not isinstance(transaction_id, str) or (transaction_id and not wompi.TRANSACTION_ID.match(transaction_id)):
            raise DomainError('INVALID', 'Identificador de transacción no válido.')
        if _given(request.data, 'post_id'):
            post_id = _int_field(request.data, 'post_id', 'Falta indicar la clase.')
            return Response(services.confirm_post_return(request.user, post_id, transaction_id))
        session_id = _int_field(request.data, 'session_id', 'Falta indicar la tutoría.')
        session = services.confirm_return(request.user, session_id, transaction_id)
        return Response(session_payments_data(session, request.user))


class MyPayments(APIView):
    """GET /payments/mine/ — mis pagos."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        return Response(PaymentSerializer(Payment.objects.filter(payer=request.user), many=True).data)


class PostPayments(APIView):
    """GET /payments/posts/<id>/ — mi estado de pago de una publicación (antes o después de tener cupo)."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk):
        return Response(services.post_payments_data(get_object_or_404(Post, pk=pk), request.user))


class WompiWebhook(APIView):
    """POST /payments/wompi/webhook/ — eventos de Wompi. Sin sesión: la autenticidad la da la firma.

    Responde 200 cuando el evento es auténtico (aunque no haga falta hacer nada) para que Wompi no lo
    reintente. Responde 403 si la firma no cuadra y 503 si falta el secreto de eventos (Wompi reintenta).
    """
    permission_classes = [permissions.AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'wompi_webhook'

    def post(self, request):
        if not settings.WOMPI_EVENTS_SECRET:
            return Response({'code': 'PAYMENTS_DISABLED', 'detail': 'Eventos de pago no configurados.'},
                            status=status.HTTP_503_SERVICE_UNAVAILABLE)
        event = request.data if isinstance(request.data, dict) else {}
        if not wompi.verify_event(event, settings.WOMPI_EVENTS_SECRET, request.headers.get('X-Event-Checksum', '')):
            log.warning('Wompi: evento con firma inválida')
            return Response({'code': 'BAD_SIGNATURE', 'detail': 'Firma inválida.'}, status=status.HTTP_403_FORBIDDEN)
        if event.get('event') == 'transaction.updated':
            data = event.get('data') if isinstance(event.get('data'), dict) else {}
            transaction_data = data.get('transaction') if isinstance(data.get('transaction'), dict) else {}
            services.apply_transaction_event(transaction_data)
        return Response({'ok': True})


class WompiPayoutsWebhook(APIView):
    """POST /payments/wompi/payouts/webhook/ — eventos de Pagos a Terceros (dispersiones al tutor).

    Igual que el webhook de recaudo, pero con su propio secreto (`WOMPI_PAYOUTS_EVENTS_SECRET`). Responde 200
    sin llamar a Wompi: solo aplica el veredicto a la solicitud de pago. 403 si la firma no cuadra y 503 si
    falta el secreto (Wompi reintenta).
    """
    permission_classes = [permissions.AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'wompi_payouts_webhook'

    def post(self, request):
        secret = settings.WOMPI_PAYOUTS_EVENTS_SECRET
        if not secret:
            return Response({'code': 'PAYOUTS_DISABLED', 'detail': 'Eventos de Pagos a Terceros no configurados.'},
                            status=status.HTTP_503_SERVICE_UNAVAILABLE)
        event = request.data if isinstance(request.data, dict) else {}
        if not wompi.verify_event(event, secret, request.headers.get('X-Event-Checksum', '')):
            log.warning('Wompi: evento de Pagos a Terceros con firma inválida')
            return Response({'code': 'BAD_SIGNATURE', 'detail': 'Firma inválida.'}, status=status.HTTP_403_FORBIDDEN)
        payouts.apply_wompi_event(event)
        return Response({'ok': True})


class RefundSerializer(PaymentSerializer):
    payer_name = serializers.CharField(source='payer.full_name')
    # Para que el administrador ubique a quien pagó y lo contacte por la devolución (solo en este panel).
    payer_email = serializers.CharField(source='payer.email')
    payer_phone = serializers.CharField(source='payer.phone')
    reference = serializers.CharField()
    refund_error = serializers.CharField()

    class Meta(PaymentSerializer.Meta):
        fields = PaymentSerializer.Meta.fields + ['payer_name', 'payer_email', 'payer_phone', 'reference', 'refund_error']


class AdminRefunds(APIView):
    """GET /admin/payments/refunds/ — reembolsos por hacer o en curso. Un pago devuelto no aparece aquí."""
    permission_classes = [IsPlatformAdmin]

    def get(self, request):
        qs = (Payment.objects.filter(refund_status__in=[Payment.Refund.PENDING, Payment.Refund.PROCESSING])
              .select_related('payer').order_by('id'))
        return Response(RefundSerializer(qs, many=True).data)


class AdminRefundMarkDone(APIView):
    """POST /admin/payments/<id>/mark-refunded/ — el administrador ya devolvió el dinero por fuera. Una sola vez: un pago
    devuelto responde 409 ALREADY_REFUNDED. No llama a Wompi."""
    permission_classes = [IsPlatformAdmin]

    def post(self, request, pk):
        return Response(RefundSerializer(services.mark_refunded_manually(request.user, pk)).data)
