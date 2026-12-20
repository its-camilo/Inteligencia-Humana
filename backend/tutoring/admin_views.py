"""Administración: datos sintéticos de prueba y métricas (solo cuentas con is_admin)."""
from datetime import date

from django.shortcuts import get_object_or_404
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts import audit
from accounts.models import AdminAuditLog
from accounts.permissions import IsPlatformAdmin
from config.errors import DomainError
from config.search import match_words

from . import attendance, metrics, synthetic, timeline
from .models import AttendanceAppeal, Post, TutoringSession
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


def _id_param(request, name: str) -> int | None:
    value = request.query_params.get(name)
    if not value:
        return None
    if not value.isdigit():
        raise DomainError('INVALID', f'"{name}" debe ser un número.')
    return int(value)


class Metrics(APIView):
    """GET /api/admin/metrics/?from=&to=&include_demo=1&subject_id=&tutor_id=&status= → tablero de métricas."""
    permission_classes = [IsPlatformAdmin]

    def get(self, request):
        start, end = _date_param(request, 'from'), _date_param(request, 'to')
        if start and end and end < start:
            raise DomainError('INVALID', 'La fecha final no puede ser anterior a la inicial.')
        include_demo = request.query_params.get('include_demo', '').lower() in ('1', 'true', 'yes')
        status = request.query_params.get('status') or None
        if status and status not in TutoringSession.Status.values:
            raise DomainError('INVALID', 'El estado debe ser SCHEDULED, COMPLETED o CANCELLED.')
        return Response(metrics.collect(start, end, include_demo, subject_id=_id_param(request, 'subject_id'),
                                        tutor_id=_id_param(request, 'tutor_id'), status=status))


class TimelinePosts(APIView):
    """GET /api/admin/timeline/posts/?text=&limit=30 → publicaciones recientes, para elegir una línea de tiempo."""
    permission_classes = [IsPlatformAdmin]

    def get(self, request):
        p = request.query_params
        try:
            limit = min(max(int(p.get('limit', 30)), 1), 100)
        except ValueError:
            raise DomainError('INVALID', 'El límite debe ser un número.')
        qs = Post.objects.select_related('author', 'subject').order_by('-published_at', '-id')
        qs = match_words(qs, p.get('text'), 'title', 'author__full_name', 'subject__name')
        return Response([{
            'id': str(post.pk), 'title': post.title, 'type': post.type, 'status': post.status,
            'author': post.author.full_name, 'subject': post.subject.name,
            'starts_at': post.starts_at.isoformat(), 'published_at': post.published_at.isoformat(),
        } for post in qs[:limit]])


class Timeline(APIView):
    """GET /api/admin/timeline/?post_id=<id> o ?session_id=<id> → todo lo que pasó con esa publicación."""
    permission_classes = [IsPlatformAdmin]

    def get(self, request):
        p = request.query_params
        if p.get('post_id'):
            post = get_object_or_404(Post.objects.select_related('author', 'subject'), pk=p['post_id'])
        elif p.get('session_id'):
            session = get_object_or_404(TutoringSession.objects.select_related('post'), pk=p['session_id'])
            post = get_object_or_404(Post.objects.select_related('author', 'subject'), pk=session.post_id)
        else:
            raise DomainError('INVALID', 'Indica post_id o session_id.')
        return Response(timeline.post_timeline(post))


def _appeal_row(appeal: AttendanceAppeal) -> dict:
    report = appeal.report
    session = report.session
    return {
        'id': str(appeal.pk), 'status': appeal.status, 'text': appeal.text,
        'created_at': appeal.created_at.isoformat(),
        'session_id': str(session.pk), 'post_title': session.post.title,
        'subject': session.post.subject.name, 'starts_at': session.post.starts_at.isoformat(),
        'reporter_name': report.reporter.full_name, 'attendee_name': report.attendee.full_name,
        'marked_at': report.created_at.isoformat(),
        'resolved_at': appeal.resolved_at.isoformat() if appeal.resolved_at else None,
        'resolved_by': appeal.resolved_by.full_name if appeal.resolved_by else None,
        'resolution_note': appeal.resolution_note,
    }


class AttendanceAppealList(APIView):
    """GET /admin/attendance-appeals/?status=PENDING|UPHELD|REVOKED (por defecto PENDING), las más viejas primero."""
    permission_classes = [IsPlatformAdmin]

    def get(self, request):
        status_filter = request.query_params.get('status', AttendanceAppeal.Status.PENDING)
        if status_filter not in AttendanceAppeal.Status.values:
            raise DomainError('INVALID', 'El estado debe ser PENDING, UPHELD o REVOKED.')
        qs = (AttendanceAppeal.objects.filter(status=status_filter)
              .select_related('report__session__post__subject', 'report__reporter', 'report__attendee', 'resolved_by')
              .order_by('created_at', 'id'))
        return Response([_appeal_row(a) for a in qs])


class AttendanceAppealResolve(APIView):
    """POST /admin/attendance-appeals/<id>/resolve/ {decision: UPHOLD|REVOKE, note} (motivo de al menos 5 caracteres)."""
    permission_classes = [IsPlatformAdmin]

    def post(self, request, pk):
        appeal = attendance.resolve_appeal(request.user, pk, request.data.get('decision'), request.data.get('note'))
        appeal = AttendanceAppeal.objects.select_related('report__session__post__subject', 'report__reporter',
                                                         'report__attendee', 'resolved_by').get(pk=appeal.pk)
        return Response(_appeal_row(appeal))
