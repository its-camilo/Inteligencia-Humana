import logging

from django.conf import settings
from django.db.models import Q
from django.utils import timezone
from rest_framework import permissions, serializers, status
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from accounts.permissions import IsPlatformAdmin
from config.errors import DomainError
from tutoring import services as tutoring_services
from tutoring.models import Post, PostResponse, SessionParticipant, TutoringSession
from tutoring.serializers import PostViewSerializer
from tutoring.views import posts_by_id

from . import services, wompi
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


class Checkout(APIView):
    """POST /payments/checkout/ {response_id} (cupo reservado) o {session_id} (tutoría ya agendada).

    Devuelve la URL del checkout de Wompi para pagar.
    """
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        if request.data.get('response_id') not in (None, ''):
            response_id = _int_field(request.data, 'response_id', 'Falta indicar la reserva.')
            return Response(services.create_reservation_checkout(request.user, response_id),
                            status=status.HTTP_201_CREATED)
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
    """POST /payments/confirm/ {session_id, transaction_id?} — al volver del checkout, confirma con Wompi.

    Devuelve lo mismo que GET /payments/sessions/<id>/. Es la "segunda confirmación": no depende de que
    el webhook haya llegado ni de lo que diga la URL de regreso.
    """
    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'payments_confirm'

    def post(self, request):
        transaction_id = request.data.get('transaction_id') or ''
        if not isinstance(transaction_id, str) or (transaction_id and not wompi.TRANSACTION_ID.match(transaction_id)):
            raise DomainError('INVALID', 'Identificador de transacción no válido.')
        if request.data.get('response_id') not in (None, ''):
            response_id = _int_field(request.data, 'response_id', 'Falta indicar la reserva.')
            return Response(services.confirm_reservation_return(request.user, response_id, transaction_id))
        session_id = _int_field(request.data, 'session_id', 'Falta indicar la tutoría.')
        session = services.confirm_return(request.user, session_id, transaction_id)
        return Response(session_payments_data(session, request.user))


class MyPayments(APIView):
    """GET /payments/mine/ — mis pagos."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        return Response(PaymentSerializer(Payment.objects.filter(payer=request.user), many=True).data)


class MyReservations(APIView):
    """GET /payments/reservations/mine/ — cupos apartados que esperan pago.

    Para quien paga (`my_role` LEARNER) trae su estado de pago. Para el tutor solo indica que hay un cupo
    esperando pago. Al aprobarse el pago, la reserva deja de salir aquí y aparece como tutoría agendada.
    """
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        tutoring_services.release_expired_reservations()
        user = request.user
        qs = (PostResponse.objects.select_related('post', 'responder')
              .filter(status=PostResponse.Status.AWAITING_PAYMENT, payment_due_at__gt=timezone.now())
              .filter(Q(responder=user) | Q(post__author=user))
              .order_by('payment_due_at', 'id'))
        posts = posts_by_id(r.post_id for r in qs)
        return Response([_reservation_view(r, user, posts[r.post_id]) for r in qs])


def _reservation_view(response: PostResponse, user, post: Post) -> dict:
    """Una reserva vista por uno de sus dos lados. En una solicitud el aprendiz es el autor; en una oferta, quien tomó el cupo."""
    is_learner = services.reservation_learner_id(response) == user.pk
    if post.type == Post.Type.REQUEST:
        learner, tutor = post.author, response.responder
    else:
        learner, tutor = response.responder, post.author
    return {
        'id': str(response.pk),
        'my_role': SessionParticipant.Role.LEARNER if is_learner else SessionParticipant.Role.TUTOR,
        'status': response.status, 'price': post.price, 'currency': 'COP',
        'payment_due_at': response.payment_due_at, 'post': PostViewSerializer(post).data,
        'learner_name': learner.full_name, 'tutor_name': tutor.full_name,
        'my_status': services.my_status_for_post(post, user) if is_learner else None,
    }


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


class RefundSerializer(PaymentSerializer):
    payer_name = serializers.CharField(source='payer.full_name')
    reference = serializers.CharField()
    refund_error = serializers.CharField()

    class Meta(PaymentSerializer.Meta):
        fields = PaymentSerializer.Meta.fields + ['payer_name', 'reference', 'refund_error']


class AdminRefunds(APIView):
    """GET /admin/payments/refunds/ — reembolsos por hacer o en curso."""
    permission_classes = [IsPlatformAdmin]

    def get(self, request):
        qs = (Payment.objects.filter(refund_status__in=[Payment.Refund.PENDING, Payment.Refund.PROCESSING])
              .select_related('payer').order_by('id'))
        return Response(RefundSerializer(qs, many=True).data)


class AdminRefundRetry(APIView):
    """POST /admin/payments/<id>/refund/ — reintenta el reembolso con Wompi."""
    permission_classes = [IsPlatformAdmin]

    def post(self, request, pk):
        payment = services.attempt_refund(pk)
        return Response(RefundSerializer(payment).data)


class AdminRefundMarkDone(APIView):
    """POST /admin/payments/<id>/mark-refunded/ — ya se devolvió el dinero por fuera de la plataforma."""
    permission_classes = [IsPlatformAdmin]

    def post(self, request, pk):
        return Response(RefundSerializer(services.mark_refunded_manually(request.user, pk)).data)
