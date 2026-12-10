"""Administración: datos sintéticos de prueba y métricas (solo cuentas con is_admin)."""
from datetime import date

from rest_framework.response import Response
from rest_framework.views import APIView

from accounts import audit
from accounts.models import AdminAuditLog
from accounts.permissions import IsPlatformAdmin
from config.errors import DomainError

from . import metrics, synthetic
from .serializers import SyntheticDataSerializer


class SyntheticData(APIView):
    """GET y PATCH /api/admin/synthetic-data/ {enabled} → estado de las cuentas demo."""
    permission_classes = [IsPlatformAdmin]

    def get(self, request):
        return Response(SyntheticDataSerializer(synthetic.status()).data)

    def patch(self, request):
        s = SyntheticDataSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        enabled = s.validated_data['enabled']
        if enabled:
            synthetic.enable()
        else:
            synthetic.disable()
        audit.record(request.user, AdminAuditLog.Action.SYNTHETIC_ENABLED if enabled
                     else AdminAuditLog.Action.SYNTHETIC_DISABLED, target_type='synthetic-data')
        return Response(SyntheticDataSerializer(synthetic.status()).data)


def _date_param(request, name: str) -> date | None:
    value = request.query_params.get(name)
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise DomainError('INVALID', f'"{name}" debe ser una fecha con el formato AAAA-MM-DD.')


class Metrics(APIView):
    """GET /api/admin/metrics/?from=AAAA-MM-DD&to=AAAA-MM-DD&include_demo=1 → usuarios, tutorías por materia, cancelaciones."""
    permission_classes = [IsPlatformAdmin]

    def get(self, request):
        start, end = _date_param(request, 'from'), _date_param(request, 'to')
        if start and end and end < start:
            raise DomainError('INVALID', 'La fecha final no puede ser anterior a la inicial.')
        include_demo = request.query_params.get('include_demo', '').lower() in ('1', 'true', 'yes')
        return Response(metrics.collect(start, end, include_demo))
