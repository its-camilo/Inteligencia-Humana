"""Traducen modelos a JSON y validan lo que llega.

Los ids salen como texto porque el frontend los compara con valores de la URL.
Los nombres van en snake_case; el cliente HTTP del front los pasa a camelCase.
"""
from rest_framework import serializers

from catalog.models import Category, Subject
from reviews.stats import rating_of
from tutoring.models import SessionParticipant, TutoringSession

from .models import Account, AvailabilitySlot, TutorProfile
from .permissions import is_effective_admin


def completed_tutorings_of(account: Account) -> int:
    """Tutorías realizadas como tutor. Usa la anotación de la consulta si existe (sin N+1)."""
    value = getattr(account, 'completed_tutorings', None)
    if value is None:  # objeto suelto, sin anotar: una sola consulta
        value = account.participations.filter(
            role=SessionParticipant.Role.TUTOR, session__status=TutoringSession.Status.COMPLETED).count()
    return value


class SlotSerializer(serializers.ModelSerializer):
    """Franja semanal: `weekday` 0 (lunes) a 6 (domingo), o null para todos los días.

    Para varios días a la misma hora se envía `weekdays` (p. ej. [0, 2, 4]): el servidor crea una franja
    por cada día marcado. Debe haber al menos uno. Solo se escribe; no vuelve en la respuesta.
    """
    id = serializers.CharField(read_only=True)
    weekday = serializers.ChoiceField(choices=AvailabilitySlot.Weekday.choices, allow_null=True, required=False)
    weekdays = serializers.ListField(
        child=serializers.ChoiceField(choices=AvailabilitySlot.Weekday.choices), required=False, write_only=True)
    start_time = serializers.TimeField(format='%H:%M')
    end_time = serializers.TimeField(format='%H:%M')

    class Meta:
        model = AvailabilitySlot
        fields = ['id', 'weekday', 'weekdays', 'start_time', 'end_time']

    def validate(self, data):
        if data['end_time'] <= data['start_time']:
            raise serializers.ValidationError('La franja debe terminar después de empezar.')
        if 'weekdays' in data:
            if not data['weekdays']:
                raise serializers.ValidationError('Marca al menos un día de la semana para esta franja.')
            data['weekdays'] = sorted(set(data['weekdays']))
        return data


class TutorProfileSerializer(serializers.ModelSerializer):
    id = serializers.CharField(read_only=True)
    account_id = serializers.CharField(read_only=True)
    subject_ids = serializers.PrimaryKeyRelatedField(
        source='subjects', queryset=Subject.objects.all(), many=True)
    availability = SlotSerializer(many=True)
    approval_status = serializers.CharField(read_only=True)

    class Meta:
        model = TutorProfile
        fields = ['id', 'account_id', 'bio', 'active', 'approval_status', 'subject_ids', 'availability']

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data['subject_ids'] = [str(x) for x in data['subject_ids']]
        # Igual en cualquier motor de BD: todos los días primero, luego lunes a domingo, por hora.
        data['availability'].sort(key=lambda x: (-1 if x['weekday'] is None else x['weekday'], x['start_time']))
        return data

    def validate(self, data):
        if data.get('active') and not data.get('subjects'):
            raise serializers.ValidationError('Elige al menos una materia que puedas enseñar.')
        return data


class OwnTutorProfileSerializer(TutorProfileSerializer):
    """Mi perfil de tutor: además del estado de revisión, el motivo si me lo rechazaron."""

    class Meta(TutorProfileSerializer.Meta):
        fields = TutorProfileSerializer.Meta.fields + ['review_note']


class PublicAccountSerializer(serializers.ModelSerializer):
    """Lo que otros usuarios ven: sin correo ni teléfono (Ley 1581)."""
    id = serializers.CharField(read_only=True)
    has_tutor_profile = serializers.BooleanField(source='is_active_tutor', read_only=True)

    class Meta:
        model = Account
        fields = ['id', 'full_name', 'faculty', 'has_tutor_profile']


class TutorReputationSerializer(PublicAccountSerializer):
    """Cuenta pública con su reputación real: tutorías realizadas y promedio de reseñas visibles (null si no hay)."""
    completed_tutorings = serializers.SerializerMethodField()
    rating_avg = serializers.SerializerMethodField()
    rating_count = serializers.SerializerMethodField()

    class Meta(PublicAccountSerializer.Meta):
        fields = PublicAccountSerializer.Meta.fields + ['completed_tutorings', 'rating_avg', 'rating_count']

    def get_completed_tutorings(self, obj) -> int:
        return completed_tutorings_of(obj)

    def get_rating_avg(self, obj):
        return rating_of(obj)[0]

    def get_rating_count(self, obj) -> int:
        return rating_of(obj)[1]


class AccountSerializer(serializers.ModelSerializer):
    """La cuenta de quien inició sesión. Es la única vista que incluye el teléfono."""
    id = serializers.CharField(read_only=True)
    institutional_email = serializers.EmailField(source='email', read_only=True)
    interest_category_ids = serializers.PrimaryKeyRelatedField(
        source='interest_categories', queryset=Category.objects.all(), many=True, required=False)
    tutor_profile = serializers.SerializerMethodField()
    created_at = serializers.DateTimeField(source='date_joined', read_only=True)
    is_admin = serializers.SerializerMethodField()
    completed_tutorings = serializers.SerializerMethodField()
    rating_avg = serializers.SerializerMethodField()
    rating_count = serializers.SerializerMethodField()

    class Meta:
        model = Account
        fields = ['id', 'full_name', 'institutional_email', 'faculty', 'program', 'semester', 'phone',
                  'active_role', 'interest_category_ids', 'tutor_profile', 'created_at', 'is_admin',
                  'completed_tutorings', 'rating_avg', 'rating_count']

    def get_is_admin(self, obj) -> bool:
        # Efectivo: un `is_admin` viejo en BD de una cuenta Google no se expone.
        return is_effective_admin(obj)

    def get_completed_tutorings(self, obj) -> int:
        return completed_tutorings_of(obj)

    def get_rating_avg(self, obj):
        return rating_of(obj)[0]

    def get_rating_count(self, obj) -> int:
        return rating_of(obj)[1]

    def get_tutor_profile(self, obj):
        profile = getattr(obj, 'tutor_profile', None)
        return OwnTutorProfileSerializer(profile).data if profile else None

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data['interest_category_ids'] = [str(x) for x in data['interest_category_ids']]
        return data

    def validate_phone(self, value):
        # El campo es blank=True en BD (cuentas Google y seed nacen sin teléfono); la obligación es al guardar.
        if not value.strip():
            raise serializers.ValidationError('Escribe tu teléfono. Lo necesitamos para que tus contrapartes te contacten.')
        return value.strip()

    def validate_active_role(self, role):
        if role == Account.Role.TUTOR and not self.instance.is_active_tutor:
            profile = getattr(self.instance, 'tutor_profile', None)
            if profile and profile.active and profile.approval_status == TutorProfile.Approval.PENDING:
                raise serializers.ValidationError('Tu perfil de tutor está en revisión. Te dejamos enseñar apenas lo aprueben.')
            if profile and profile.active and profile.approval_status == TutorProfile.Approval.REJECTED:
                raise serializers.ValidationError('Tu perfil de tutor no fue aprobado. Corrígelo y envíalo de nuevo.')
            raise serializers.ValidationError('Primero activa tu perfil de tutor.')
        return role


class TutorCardSerializer(TutorReputationSerializer):
    """Resultado de la búsqueda de tutores y su perfil público (HU-06, HU-07)."""
    tutor_profile = TutorProfileSerializer(read_only=True)

    class Meta(TutorReputationSerializer.Meta):
        fields = TutorReputationSerializer.Meta.fields + ['program', 'semester', 'tutor_profile']


class SignUpSerializer(serializers.Serializer):
    sign_up_token = serializers.CharField()
    full_name = serializers.CharField(min_length=3, max_length=120)
    faculty = serializers.CharField(max_length=80, required=False, allow_blank=True, allow_null=True)
    interest_category_ids = serializers.PrimaryKeyRelatedField(
        queryset=Category.objects.all(), many=True, required=False)
    consent = serializers.BooleanField()
