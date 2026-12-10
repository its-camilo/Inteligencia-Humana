from django.db.models import Avg, Count
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsPlatformAdmin
from accounts.services import get_tutor
from config.errors import DomainError

from . import services
from .models import Review
from .serializers import (AdminReviewSerializer, MyReviewSerializer, ReviewInputSerializer,
                          ReviewViewSerializer)

PUBLIC_PAGE = 50
ADMIN_PAGE = 100


class SessionReview(APIView):
    """POST /sessions/<id>/review/ {rating, comment?} — califico al tutor de una tutoría realizada."""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk):
        s = ReviewInputSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        review = services.create_review(request.user, pk, s.validated_data['rating'], s.validated_data['comment'])
        return Response(MyReviewSerializer(review).data, status=status.HTTP_201_CREATED)


class TutorReviews(APIView):
    """GET /tutors/<id>/reviews/ — promedio y reseñas visibles del tutor (las más recientes primero)."""
    permission_classes = [permissions.AllowAny]

    def get(self, request, pk):
        tutor = get_tutor(pk)
        visible = Review.objects.filter(tutor=tutor, status=Review.Status.VISIBLE)
        agg = visible.aggregate(a=Avg('rating'), c=Count('pk'))
        rows = visible.select_related('reviewer')[:PUBLIC_PAGE]
        return Response({'average': round(float(agg['a']), 1) if agg['a'] is not None else None, 'count': agg['c'],
                         'results': ReviewViewSerializer(rows, many=True).data})


class AdminReviewList(APIView):
    """GET /admin/reviews/?status=VISIBLE|HIDDEN — para moderar. Sin filtro, todas."""
    permission_classes = [IsPlatformAdmin]

    def get(self, request):
        qs = Review.objects.select_related('reviewer', 'tutor', 'moderated_by', 'session__post')
        wanted = request.query_params.get('status')
        if wanted:
            if wanted not in Review.Status.values:
                raise DomainError('INVALID', 'El estado debe ser VISIBLE o HIDDEN.')
            qs = qs.filter(status=wanted)
        return Response(AdminReviewSerializer(qs[:ADMIN_PAGE], many=True).data)


class _Moderation(APIView):
    permission_classes = [IsPlatformAdmin]
    hide: bool

    def post(self, request, pk):
        review = services.moderate(request.user, pk, self.hide, str(request.data.get('reason', '')))
        review = Review.objects.select_related('reviewer', 'tutor', 'moderated_by', 'session__post').get(pk=review.pk)
        return Response(AdminReviewSerializer(review).data)


class AdminReviewHide(_Moderation):
    """POST /admin/reviews/<id>/hide/ {reason} (obligatorio)."""
    hide = True


class AdminReviewRestore(_Moderation):
    """POST /admin/reviews/<id>/restore/."""
    hide = False
