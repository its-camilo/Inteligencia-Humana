"""API de administración de cuentas: revisión de tutores y registro de auditoría.

Todas las vistas exigen `IsPlatformAdmin` (sin sesión 401, sin permiso 403). Cada decisión
queda en el registro de auditoría.
"""
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from config.cache import invalidate_public
from config.errors import DomainError

from . import audit
from .models import Account, AdminAuditLog, TutorProfile
from .permissions import IsPlatformAdmin

PAGE_SIZE = 50


class TutorReviewSerializer(serializers.ModelSerializer):
    """Lo que el administrador necesita para decidir sobre un tutor."""
    id = serializers.CharField(source='account_id', read_only=True)
    full_name = serializers.CharField(source='account.full_name')
    institutional_email = serializers.EmailField(source='account.email')
    faculty = serializers.CharField(source='account.faculty')
    program = serializers.CharField(source='account.program')
    subjects = serializers.SerializerMethodField()
    reviewed_by = serializers.SerializerMethodField()

    class Meta:
        model = TutorProfile
        fields = ['id', 'full_name', 'institutional_email', 'faculty', 'program', 'bio', 'subjects', 'active',
                  'approval_status', 'review_note', 'reviewed_at', 'reviewed_by']

    def get_subjects(self, obj):
        return [s.name for s in obj.subjects.all()]

    def get_reviewed_by(self, obj):
        return obj.reviewed_by.full_name if obj.reviewed_by else None


class TutorDecisionSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=300, required=False, allow_blank=True, default='')


def _profile(pk: int) -> TutorProfile:
    return get_object_or_404(TutorProfile.objects.select_related('account', 'reviewed_by')
                             .prefetch_related('subjects'), account_id=pk)


@transaction.atomic
def review_tutor(admin: Account, account_id: int, approved: bool, reason: str) -> TutorProfile:
    """Aprueba o rechaza un perfil de tutor. Rechazar exige un motivo que verá el tutor."""
    reason = reason.strip()
    if not approved and len(reason) < 5:
        raise DomainError('REASON_REQUIRED', 'Escribe el motivo del rechazo (mínimo 5 caracteres). El tutor lo verá.')
    profile = TutorProfile.objects.select_for_update().get(account_id=account_id)
    profile.approval_status = TutorProfile.Approval.APPROVED if approved else TutorProfile.Approval.REJECTED
    profile.review_note = reason
    profile.reviewed_at = timezone.now()
    profile.reviewed_by = admin
    profile.save(update_fields=['approval_status', 'review_note', 'reviewed_at', 'reviewed_by'])
    account = profile.account
    if not approved and account.active_role == Account.Role.TUTOR:
        account.active_role = Account.Role.LEARNER
        account.save(update_fields=['active_role'])
    audit.record_on_account(
        admin, AdminAuditLog.Action.TUTOR_APPROVED if approved else AdminAuditLog.Action.TUTOR_REJECTED,
        account, detail=reason)
    invalidate_public()  # la búsqueda de tutores y las cuentas públicas cambian
    return profile


class TutorReviewList(APIView):
    """GET /admin/tutors/?status=PENDING|APPROVED|REJECTED (por defecto PENDING). Solo perfiles activados."""
    permission_classes = [IsPlatformAdmin]

    def get(self, request):
        status_filter = request.query_params.get('status', TutorProfile.Approval.PENDING)
        if status_filter not in TutorProfile.Approval.values:
            raise DomainError('INVALID', 'El estado debe ser PENDING, APPROVED o REJECTED.')
        qs = (TutorProfile.objects.filter(active=True, approval_status=status_filter)
              .select_related('account', 'reviewed_by').prefetch_related('subjects').order_by('id'))
        return Response(TutorReviewSerializer(qs, many=True).data)


class _TutorDecision(APIView):
    permission_classes = [IsPlatformAdmin]
    approved: bool

    def post(self, request, pk):
        s = TutorDecisionSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        review_tutor(request.user, pk, self.approved, s.validated_data['reason'])
        return Response(TutorReviewSerializer(_profile(pk)).data)


class TutorApprove(_TutorDecision):
    """POST /admin/tutors/<id de cuenta>/approve/ {reason?}."""
    approved = True


class TutorReject(_TutorDecision):
    """POST /admin/tutors/<id de cuenta>/reject/ {reason} (obligatorio)."""
    approved = False


class AuditLogSerializer(serializers.ModelSerializer):
    id = serializers.CharField(read_only=True)
    action_label = serializers.CharField(source='get_action_display', read_only=True)
    actor_id = serializers.CharField(allow_null=True)

    class Meta:
        model = AdminAuditLog
        fields = ['id', 'actor_id', 'actor_label', 'action', 'action_label', 'target_type', 'target_id',
                  'target_label', 'detail', 'created_at']


class AuditLogList(APIView):
    """GET /admin/audit/?action=&actor_id=&page=1 → las más recientes primero."""
    permission_classes = [IsPlatformAdmin]

    def get(self, request):
        p = request.query_params
        qs = AdminAuditLog.objects.all()
        if p.get('action'):
            qs = qs.filter(action=p['action'])
        if p.get('actor_id'):
            qs = qs.filter(actor_id=p['actor_id'])
        try:
            page = max(int(p.get('page', 1)), 1)
        except ValueError:
            raise DomainError('INVALID', 'La página debe ser un número.')
        total = qs.count()
        rows = qs[(page - 1) * PAGE_SIZE: page * PAGE_SIZE]
        return Response({'count': total, 'page': page, 'page_size': PAGE_SIZE,
                         'results': AuditLogSerializer(rows, many=True).data})
