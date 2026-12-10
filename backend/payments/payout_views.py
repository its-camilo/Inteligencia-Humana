"""API de la distribución manual de pagos: el tutor pide su pago, el estudiante deja su opinión.

El administrador decide desde el admin de Django (`payments/admin.py`) o desde la API de administración de abajo.
"""
from datetime import date

from django.http import FileResponse
from django.shortcuts import get_object_or_404
from rest_framework import permissions, status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsPlatformAdmin
from config.errors import DomainError
from reviews.serializers import MyReviewSerializer, ReviewInputSerializer
from tutoring.models import SessionParticipant, TutoringSession

from . import payouts
from .models import PayoutEvidence, PayoutRequest


def _session_and_role(request, pk: int):
    """La tutoría y el papel de quien pregunta. Quien no participa recibe 403."""
    session = TutoringSession.objects.select_related('post__subject').get(pk=pk)
    me = session.participants.filter(account=request.user).first()
    if me is None:
        raise DomainError('FORBIDDEN', 'No participas en esta tutoría.', status.HTTP_403_FORBIDDEN)
    return session, me.role


class PayoutStatus(APIView):
    """GET /payments/payouts/sessions/<id>/ — lo que toca ver a esta persona en el pago de la tutoría."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk):
        session, role = _session_and_role(request, pk)
        if role == SessionParticipant.Role.TUTOR:
            return Response({'role': role, **payouts.tutor_view(session, request.user)})
        return Response({'role': role, **payouts.learner_view(session, request.user)})


class PayoutRequestCreate(APIView):
    """POST /payments/payouts/sessions/<id>/request/ (multipart) — el tutor pide el pago.

    Campos: `summary` (texto, 20 a 1000 caracteres) y `files` (una o más fotos o un PDF, hasta 8 archivos).
    """
    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request, pk):
        session, role = _session_and_role(request, pk)
        if role != SessionParticipant.Role.TUTOR:
            raise DomainError('FORBIDDEN', 'Solo el tutor puede pedir el pago.', status.HTTP_403_FORBIDDEN)
        payouts.submit_request(request.user, session.pk, request.data.get('summary'), request.FILES.getlist('files'))
        return Response({'role': role, **payouts.tutor_view(session, request.user)}, status=status.HTTP_201_CREATED)


class PayoutOpinion(APIView):
    """POST /payments/payouts/sessions/<id>/opinion/ {rating, comment?} — opinión del estudiante.

    Es la reseña de `reviews` (misma regla: una por tutoría, solo quien recibió la tutoría). Además,
    si ya llegó la solicitud del tutor y esta era la última opinión que faltaba, pasa a revisión.
    """
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk):
        session, role = _session_and_role(request, pk)
        if role != SessionParticipant.Role.LEARNER:
            raise DomainError('NOT_LEARNER', 'Solo quien recibió la tutoría deja su opinión.', status.HTTP_403_FORBIDDEN)
        data = ReviewInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        review = payouts.record_opinion(request.user, pk, data.validated_data['rating'], data.validated_data['comment'])
        return Response(MyReviewSerializer(review).data, status=status.HTTP_201_CREATED)


# ---------- Administrador: revisión de la solicitud (el front de admin la usa) ----------

ADMIN_PAGE = 100


def _date_or_error(value):
    try:
        return date.fromisoformat(str(value))
    except (TypeError, ValueError):
        raise DomainError('DATE_REQUIRED', 'Indica la fecha en que se envió el pago (AAAA-MM-DD).')


class AdminPayoutList(APIView):
    """GET /admin/payments/payouts/?status=… — solicitudes de pago, las más nuevas primero (100 como máximo)."""
    permission_classes = [IsPlatformAdmin]

    def get(self, request):
        qs = PayoutRequest.objects.select_related('session__post', 'tutor', 'reviewed_by', 'sent_by').order_by('-id')
        wanted = request.query_params.get('status')
        if wanted:
            if wanted not in PayoutRequest.Status.values:
                raise DomainError('INVALID', 'Estado de pago no válido.')
            qs = qs.filter(status=wanted)
        return Response([payouts.admin_view(p) for p in qs[:ADMIN_PAGE]])


class AdminPayoutApprove(APIView):
    """POST /admin/payments/payouts/<id>/approve/ — aprueba una solicitud en revisión."""
    permission_classes = [IsPlatformAdmin]

    def post(self, request, pk):
        return Response(payouts.admin_view(payouts.approve(request.user, pk)))


class AdminPayoutReject(APIView):
    """POST /admin/payments/payouts/<id>/reject/ {reason} — rechaza con motivo (10 a 300 caracteres)."""
    permission_classes = [IsPlatformAdmin]

    def post(self, request, pk):
        return Response(payouts.admin_view(payouts.reject(request.user, pk, request.data.get('reason'))))


class AdminPayoutMarkSent(APIView):
    """POST /admin/payments/payouts/<id>/mark-sent/ {sent_on: AAAA-MM-DD, reference} — transferencia hecha."""
    permission_classes = [IsPlatformAdmin]

    def post(self, request, pk):
        sent_on = _date_or_error(request.data.get('sent_on'))
        return Response(payouts.admin_view(payouts.mark_sent(request.user, pk, sent_on, request.data.get('reference'))))


class AdminPayoutEvidence(APIView):
    """GET /admin/payments/payouts/<id>/evidence/<evidence_id>/ — descarga una foto o PDF de la práctica."""
    permission_classes = [IsPlatformAdmin]

    def get(self, request, pk, evidence_id):
        evidence = get_object_or_404(PayoutEvidence, pk=evidence_id, payout_id=pk)
        return FileResponse(evidence.file.open('rb'), as_attachment=True, filename=evidence.original_name,
                            content_type=evidence.content_type)
