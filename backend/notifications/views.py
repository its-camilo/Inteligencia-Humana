"""Centro de notificaciones: cada persona solo ve y marca los suyos."""
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from . import inbox
from .models import InAppNotification
from .serializers import InAppNotificationSerializer


def unread_of(account) -> int:
    return InAppNotification.objects.filter(recipient=account, read_at__isnull=True).count()


class NotificationList(APIView):
    """GET /notifications/ → {unread_count, results (los 50 más recientes)}."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        inbox.send_due_reminders(account=request.user)  # sin depender de que el temporizador ya haya corrido
        rows = InAppNotification.objects.filter(recipient=request.user)[:inbox.KEEP_LAST]
        return Response({'unread_count': unread_of(request.user),
                         'results': InAppNotificationSerializer(rows, many=True).data})


class UnreadCount(APIView):
    """GET /notifications/unread-count/ → {count}. Liviano: lo consulta el menú cada cierto tiempo."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        inbox.send_due_reminders(account=request.user)
        return Response({'count': unread_of(request.user)})


class MarkRead(APIView):
    """POST /notifications/<id>/read/ — marca uno como leído (repetirlo no hace nada)."""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk):
        item = get_object_or_404(InAppNotification, pk=pk, recipient=request.user)
        if item.read_at is None:
            item.read_at = timezone.now()
            item.save(update_fields=['read_at'])
        return Response(InAppNotificationSerializer(item).data)


class MarkAllRead(APIView):
    """POST /notifications/read-all/ — marca todos los míos como leídos."""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        InAppNotification.objects.filter(recipient=request.user, read_at__isnull=True).update(read_at=timezone.now())
        return Response(status=status.HTTP_204_NO_CONTENT)
