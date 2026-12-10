from datetime import datetime, time

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from rest_framework import generics, permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from config.cache import invalidate_public, cached_public_list
from config.errors import DomainError
from config.search import match_words
from tutoring.models import completed_as_tutor

from . import services
from .models import Account, AvailabilitySlot, TutorProfile
from .serializers import (
    AccountSerializer, SignUpSerializer, TutorCardSerializer, TutorProfileSerializer,
)


class GoogleSignIn(APIView):
    """POST /auth/google/ {credential} → tokens o datos para completar el registro."""
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        email, name = services.verify_google_credential(request.data.get('credential', ''))
        return Response(services.start_sign_in(email, name))


class EmailSignIn(APIView):
    """POST /auth/email/ {email}. Solo en desarrollo: no verifica que el correo sea tuyo."""
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        if not settings.ALLOW_EMAIL_LOGIN:
            raise DomainError('DISABLED', 'El ingreso por correo está desactivado.', status.HTTP_404_NOT_FOUND)
        return Response(services.start_sign_in(request.data.get('email', '')))


class DemoSignIn(APIView):
    """POST /auth/demo/ → tokens de la cuenta demo de Valeria. Sin parámetros: no elige cuenta.

    Solo responde si los datos sintéticos están activos; si no, 404 con código DEMO_DISABLED
    o DEMO_NOT_FOUND. Nunca entrega una cuenta real.
    """
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        return Response(services.demo_sign_in())


class Register(APIView):
    """POST /accounts/register/ → crea la cuenta con consentimiento (HU-01)."""
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        s = SignUpSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        account = services.complete_sign_up(
            sign_up_token=s.validated_data['sign_up_token'],
            full_name=s.validated_data['full_name'],
            faculty=s.validated_data.get('faculty'),
            interest_categories=s.validated_data.get('interest_category_ids'),
            consent=s.validated_data['consent'],
        )
        return Response(services.tokens_for(account), status=status.HTTP_201_CREATED)


class Me(generics.RetrieveUpdateAPIView):
    """GET y PATCH /accounts/me/ (HU-02 y cambio de rol activo)."""
    serializer_class = AccountSerializer
    permission_classes = [permissions.IsAuthenticated]
    http_method_names = ['get', 'patch']

    def get_object(self):
        return self.request.user

    def perform_update(self, serializer):
        super().perform_update(serializer)
        invalidate_public()  # el nombre y la facultad aparecen en la cartelera y en tutores


class MyTutorProfile(APIView):
    """PUT /accounts/me/tutor-profile/ — materias, presentación y disponibilidad (HU-03, 04, 05)."""
    permission_classes = [permissions.IsAuthenticated]

    @transaction.atomic
    def put(self, request):
        s = TutorProfileSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        data = s.validated_data
        profile, _ = TutorProfile.objects.get_or_create(account=request.user)
        profile.bio = data.get('bio', '')
        profile.active = data['active']
        profile.save()
        profile.subjects.set(data['subjects'])
        profile.availability.all().delete()
        AvailabilitySlot.objects.bulk_create(
            AvailabilitySlot(tutor_profile=profile, **slot) for slot in data['availability'])
        if not profile.active and request.user.active_role == Account.Role.TUTOR:
            request.user.active_role = Account.Role.LEARNER
            request.user.save(update_fields=['active_role'])
        invalidate_public()
        return Response(AccountSerializer(request.user).data)


class PublicAccount(generics.RetrieveAPIView):
    """GET /accounts/<id>/ — perfil público, con su perfil de tutor si lo tiene (HU-07)."""
    serializer_class = TutorCardSerializer
    permission_classes = [permissions.AllowAny]
    queryset = (Account.objects.filter(is_active=True)
                .select_related('tutor_profile')
                .prefetch_related('tutor_profile__subjects', 'tutor_profile__availability')
                .annotate(completed_tutorings=completed_as_tutor()))


TUTOR_SEARCH_FIELDS = ('full_name', 'tutor_profile__bio', 'tutor_profile__subjects__name')


class TutorSearch(generics.ListAPIView):
    """GET /tutors/?subject_id=&text=&date=yyyy-mm-dd (HU-06)."""
    serializer_class = TutorCardSerializer
    permission_classes = [permissions.AllowAny]
    pagination_class = None

    def list(self, request, *args, **kwargs):
        p = request.query_params
        data = cached_public_list('tutors', request, p,
                                  lambda: list(TutorCardSerializer(self.get_queryset(), many=True).data))
        return Response(data)

    def get_queryset(self):
        qs = (Account.objects.filter(is_active=True, tutor_profile__active=True)
              .select_related('tutor_profile')
              .prefetch_related('tutor_profile__subjects', 'tutor_profile__availability')
              .annotate(completed_tutorings=completed_as_tutor()))
        p = self.request.query_params
        if p.get('subject_id'):
            qs = qs.filter(tutor_profile__subjects__id=p['subject_id'])
        qs = match_words(qs, p.get('text'), *TUTOR_SEARCH_FIELDS)
        if p.get('date'):
            day = datetime.strptime(p['date'], '%Y-%m-%d').date()
            tz = timezone.get_current_timezone()
            start = datetime.combine(day, time.min, tz)
            end = datetime.combine(day, time.max, tz)
            qs = qs.filter(tutor_profile__availability__starts_at__lte=end,
                           tutor_profile__availability__ends_at__gte=start)
        return qs.distinct().order_by('full_name')
