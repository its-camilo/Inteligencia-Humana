from django.conf import settings
from django.db import transaction
from django.http import HttpResponse
from django.db.models import Q
from rest_framework import generics, permissions, status
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from config.cache import invalidate_public, cached_public_list
from config.errors import DomainError
from config.pagination import page_payload, page_request
from config.search import match_words
from reviews.stats import rating_annotations
from tutoring.models import completed_as_tutor

from . import export, services
from .models import Account, AvailabilitySlot, FavoriteTutor, TutorProfile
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


class LocalAdminSignIn(APIView):
    """POST /auth/admin/ {username, password} → tokens del administrador local o de la cuenta de prueba.

    No usa Google ni cuentas @unal.edu.co. Limitado por intentos para frenar adivinación de contraseñas.
    La cuenta de prueba entra por este mismo ingreso, pero sin privilegios de administración.
    """
    permission_classes = [permissions.AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'admin_login'

    def post(self, request):
        return Response(services.local_sign_in(request.data.get('username', ''), request.data.get('password', '')))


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


class MyDataExport(APIView):
    """GET /accounts/me/export/?formato=json|csv — descarga mis datos (issue #93, punto 5). Ver accounts/export.py."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        fmt = request.query_params.get('formato', 'json')  # no `format`: DRF lo usa para elegir el renderer
        if fmt not in ('json', 'csv'):
            raise DomainError('INVALID', 'El formato debe ser json o csv.')
        data = export.build(request.user)
        name = f'inteligencia-humana-mis-datos-{request.user.pk}.{fmt}'
        if fmt == 'json':
            response = HttpResponse(export.to_json(data), content_type='application/json; charset=utf-8')
        else:
            response = HttpResponse(export.to_csv(data), content_type='text/csv; charset=utf-8')
        response['Content-Disposition'] = f'attachment; filename="{name}"'
        response['Cache-Control'] = 'no-store'
        return response


def expand_slots(items):
    """Convierte lo recibido en franjas concretas: una por cada día marcado (`weekdays`), o la de `weekday`."""
    for item in items:
        days = item.get('weekdays')
        base = {'start_time': item['start_time'], 'end_time': item['end_time']}
        if days is None:
            yield {**base, 'weekday': item.get('weekday')}
        else:
            for day in days:
                yield {**base, 'weekday': day}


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
        if profile.active and profile.approval_status == TutorProfile.Approval.REJECTED:
            # Quien corrige su perfil y lo vuelve a activar lo manda otra vez a revisión.
            profile.approval_status = TutorProfile.Approval.PENDING
            profile.review_note = ''
        profile.save()
        profile.subjects.set(data['subjects'])
        profile.availability.all().delete()
        AvailabilitySlot.objects.bulk_create(
            AvailabilitySlot(tutor_profile=profile, **slot) for slot in expand_slots(data['availability']))
        if not profile.active and request.user.active_role == Account.Role.TUTOR:
            request.user.active_role = Account.Role.LEARNER
            request.user.save(update_fields=['active_role'])
        invalidate_public()
        return Response(AccountSerializer(request.user).data)


class PublicAccount(generics.RetrieveAPIView):
    """GET /accounts/<id>/ — perfil público, con su perfil de tutor si lo tiene (HU-07).

    La cuenta de administración local no es una persona de la comunidad: no tiene perfil público (404).
    """
    serializer_class = TutorCardSerializer
    permission_classes = [permissions.AllowAny]
    queryset = (Account.objects.filter(is_active=True)
                .exclude(is_admin=True, is_local_admin=True)
                .select_related('tutor_profile')
                .prefetch_related('tutor_profile__subjects', 'tutor_profile__availability')
                .annotate(completed_tutorings=completed_as_tutor(), **rating_annotations()))


def weekday_param(raw: str) -> int:
    """Día de la semana del filtro: 0 (lunes) a 6 (domingo)."""
    try:
        value = int(raw)
    except (TypeError, ValueError):
        value = -1
    if not 0 <= value <= 6:
        raise DomainError('WEEKDAY', 'El día debe ser de 0 (lunes) a 6 (domingo).', 400)
    return value


TUTOR_SEARCH_FIELDS = ('full_name', 'tutor_profile__bio', 'tutor_profile__subjects__name')


class TutorSearch(generics.ListAPIView):
    """GET /tutors/?subject_id=&text=&weekday=0-6 (HU-06)."""
    serializer_class = TutorCardSerializer
    permission_classes = [permissions.AllowAny]
    pagination_class = None

    def list(self, request, *args, **kwargs):
        p = request.query_params
        request_page = page_request(p)  # se valida antes de consultar o de guardar en caché
        data = cached_public_list('tutors', request, p, lambda: self.build(request_page))
        return Response(data)

    def build(self, request_page):
        qs = self.get_queryset()
        if request_page is None:
            return list(TutorCardSerializer(qs, many=True).data)
        return page_payload(qs, request_page, lambda rows: list(TutorCardSerializer(rows, many=True).data))

    def get_queryset(self):
        qs = (Account.objects.filter(is_active=True, tutor_profile__active=True,
                                     tutor_profile__approval_status=TutorProfile.Approval.APPROVED)
              .select_related('tutor_profile')
              .prefetch_related('tutor_profile__subjects', 'tutor_profile__availability')
              .annotate(completed_tutorings=completed_as_tutor(), **rating_annotations()))
        p = self.request.query_params
        if p.get('subject_id'):
            qs = qs.filter(tutor_profile__subjects__id=p['subject_id'])
        qs = match_words(qs, p.get('text'), *TUTOR_SEARCH_FIELDS)
        if p.get('weekday') not in (None, ''):
            # Tutores con una franja ese día de la semana o con franja de todos los días.
            qs = qs.filter(Q(tutor_profile__availability__weekday=weekday_param(p['weekday']))
                           | Q(tutor_profile__availability__weekday__isnull=True))
        return qs.distinct().order_by('full_name', 'pk')


class FavoriteTutorToggle(APIView):
    """PUT /tutors/<id>/favorite/ sigue al tutor (repetirlo no hace nada). DELETE deja de seguirlo."""
    permission_classes = [permissions.IsAuthenticated]

    def put(self, request, pk):
        tutor = services.get_tutor(pk)
        if tutor.pk == request.user.pk:
            raise DomainError('OWN_PROFILE', 'No puedes agregarte a tus propios favoritos.')
        FavoriteTutor.objects.get_or_create(account=request.user, tutor=tutor)
        return Response(status=status.HTTP_204_NO_CONTENT)

    def delete(self, request, pk):
        FavoriteTutor.objects.filter(account=request.user, tutor_id=pk).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class FavoriteTutorList(generics.ListAPIView):
    """GET /favorites/ — mis tutores favoritos. Si alguno deja de ser tutor aprobado, ya no aparece."""
    serializer_class = TutorCardSerializer
    permission_classes = [permissions.IsAuthenticated]
    pagination_class = None

    def get_queryset(self):
        return (Account.objects.filter(
                    is_active=True, followers__account=self.request.user, tutor_profile__active=True,
                    tutor_profile__approval_status=TutorProfile.Approval.APPROVED)
                .select_related('tutor_profile')
                .prefetch_related('tutor_profile__subjects', 'tutor_profile__availability')
                .annotate(completed_tutorings=completed_as_tutor(), **rating_annotations())
                .order_by('-followers__created_at'))
