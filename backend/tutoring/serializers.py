from rest_framework import serializers

from accounts.serializers import PublicAccountSerializer, TutorReputationSerializer
from catalog.models import Subject
from catalog.serializers import CategorySerializer, SubjectSerializer
from payments.guard import payment_pending_ids
from reviews.serializers import MyReviewSerializer

from . import attendance
from .attendance import window_closes_at
from .limits import CAPACITY_MAX, CAPACITY_MIN, PRICE_MAX, validate_publish_price
from .models import (Post, PostResponse, SessionMessage, SessionParticipant, TutoringSession, WaitlistEntry)


def _money(n: int) -> str:
    """1000000 → '1.000.000' (separador de miles en pesos colombianos)."""
    return f'{n:,}'.replace(',', '.')


class PostInputSerializer(serializers.ModelSerializer):
    """Lo que llega al publicar (BR-03: todos estos campos son obligatorios).

    Precio: 0 (gratuita) o entre 15.000 y 500.000 COP, total de la sesión. Cupo: de 1 a 40 en una oferta.
    Estos límites solo se revisan al recibir datos nuevos: lo que ya está guardado se sigue leyendo.
    """
    subject_id = serializers.PrimaryKeyRelatedField(source='subject', queryset=Subject.objects.all())

    def validate_price(self, value: int) -> int:
        try:
            validate_publish_price(value)
        except Exception as exc:
            from config.errors import DomainError
            if isinstance(exc, DomainError):
                raise serializers.ValidationError(exc.detail) from exc
            raise
        return value

    class Meta:
        model = Post
        fields = ['type', 'subject_id', 'title', 'description', 'modality', 'place',
                  'price', 'capacity', 'starts_at', 'ends_at']
        extra_kwargs = {
            'place': {'required': False, 'allow_blank': True},
            'description': {'required': False, 'allow_blank': True},
            'price': {
                'min_value': 0, 'max_value': PRICE_MAX,
                'error_messages': {
                    'max_value': f'El precio máximo es ${_money(PRICE_MAX)} COP.',
                    'invalid': 'El precio debe ser un monto entero en pesos.',
                },
            },
            'capacity': {
                'min_value': CAPACITY_MIN, 'max_value': CAPACITY_MAX,
                'error_messages': {
                    'min_value': f'El cupo mínimo es {CAPACITY_MIN} persona.',
                    'max_value': f'El cupo máximo es {CAPACITY_MAX} personas.',
                    'invalid': 'El cupo debe ser un número entero de personas.',
                },
            },
        }


class PostEditSerializer(PostInputSerializer):
    """Lo que se puede cambiar de una publicación ya creada (issue #93, punto 6). Todo es opcional (PATCH).

    El rango del precio no se revisa aquí: `services.update_post` lo revisa solo si el precio cambia, para que una
    publicación guardada antes de un cambio de mínimo se pueda editar sin tocar el precio.
    """

    class Meta(PostInputSerializer.Meta):
        fields = ['subject_id', 'title', 'description', 'place', 'price', 'capacity', 'starts_at', 'ends_at']

    def validate_price(self, value: int) -> int:
        return value


class DirectRequestInputSerializer(PostInputSerializer):
    class Meta(PostInputSerializer.Meta):
        fields = [f for f in PostInputSerializer.Meta.fields if f not in ('type', 'capacity')]


class PostViewSerializer(serializers.ModelSerializer):
    """Publicación lista para pintar: incluye autor, materia, área y conteos."""
    id = serializers.CharField(read_only=True)
    author_id = serializers.CharField()
    subject_id = serializers.CharField()
    target_tutor_id = serializers.CharField(allow_null=True)
    author = PublicAccountSerializer()
    subject = SubjectSerializer()
    category = CategorySerializer(source='subject.category')
    response_count = serializers.IntegerField()
    accepted_count = serializers.IntegerField()

    class Meta:
        model = Post
        fields = ['id', 'author_id', 'type', 'subject_id', 'title', 'description', 'modality', 'place',
                  'price', 'capacity', 'starts_at', 'ends_at', 'status', 'published_at', 'target_tutor_id',
                  'author', 'subject', 'category', 'response_count', 'accepted_count']


class PostResponseViewSerializer(serializers.ModelSerializer):
    id = serializers.CharField(read_only=True)
    post_id = serializers.CharField()
    responder_id = serializers.CharField()
    responder = TutorReputationSerializer()

    class Meta:
        model = PostResponse
        fields = ['id', 'post_id', 'responder_id', 'message', 'status', 'created_at', 'responded_at',
                  'responder']


class ReservationResultSerializer(serializers.ModelSerializer):
    """Lo que devuelve postularse a una solicitud o responder a una directa."""
    id = serializers.CharField(read_only=True)
    post_id = serializers.CharField()
    price = serializers.IntegerField(source='post.price', read_only=True)

    class Meta:
        model = PostResponse
        fields = ['id', 'post_id', 'status', 'price']


class MyResponseSerializer(PostResponseViewSerializer):
    post = serializers.SerializerMethodField()
    status_changed_at = serializers.SerializerMethodField()

    class Meta(PostResponseViewSerializer.Meta):
        fields = PostResponseViewSerializer.Meta.fields + ['post', 'status_changed_at']

    def get_status_changed_at(self, obj):
        at = obj.responded_at or obj.created_at
        return at.isoformat() if at else None

    def get_post(self, obj):
        return PostViewSerializer(self.context['posts'][obj.post_id]).data


class ParticipantSerializer(serializers.ModelSerializer):
    account_id = serializers.CharField()

    class Meta:
        model = SessionParticipant
        fields = ['account_id', 'role']


class SessionViewSerializer(serializers.ModelSerializer):
    """Una tutoría vista por uno de sus participantes."""
    id = serializers.CharField(read_only=True)
    post_id = serializers.CharField()
    participants = ParticipantSerializer(many=True)
    post = serializers.SerializerMethodField()
    counterparts = serializers.SerializerMethodField()
    my_role = serializers.SerializerMethodField()
    i_confirmed = serializers.SerializerMethodField()
    my_review = serializers.SerializerMethodField()
    payment_required = serializers.SerializerMethodField()
    timeline = serializers.SerializerMethodField()
    my_attendance = serializers.SerializerMethodField()
    attendance_closes_at = serializers.SerializerMethodField()
    my_absence_appeals = serializers.SerializerMethodField()

    class Meta:
        model = TutoringSession
        fields = ['id', 'post_id', 'participants', 'place_or_link', 'status', 'created_at',
                  'completed_at', 'completion', 'post', 'counterparts', 'my_role', 'i_confirmed',
                  'my_review', 'payment_required', 'timeline', 'my_attendance', 'attendance_closes_at',
                  'my_absence_appeals']

    def _attendance(self, obj) -> list:
        """Registros de asistencia de esta tutoría (la vista los trae todos en una consulta)."""
        by_session = self.context.get('attendance')
        if by_session is None:
            return list(obj.attendance_reports.all())
        return by_session.get(obj.pk, [])

    def get_my_attendance(self, obj) -> bool | None:
        """Lo que dijeron de mí: True si alguien dijo que asistí, False si solo dijeron que no, None si nadie respondió."""
        about_me = [r.attended for r in self._attendance(obj) if r.attendee_id == self.context['request'].user.pk]
        return any(about_me) if about_me else None

    def get_my_absence_appeals(self, obj) -> list:
        """Marcas «no asistió» que me pusieron en esta tutoría, con su apelación (issue #93, punto 2)."""
        me = self.context['request'].user
        rows = []
        for report in self._attendance(obj):
            if report.attendee_id != me.pk or report.attended:
                continue
            appeal = attendance.appeal_of(report)
            rows.append({
                'report_id': str(report.pk),
                'appeal_status': appeal.status if appeal else None,
                'appeal_text': appeal.text if appeal else '',
                'can_appeal': attendance.can_appeal(report, me),
                'appeal_closes_at': serializers.DateTimeField().to_representation(attendance.appeal_closes_at(report)),
            })
        return rows

    def get_attendance_closes_at(self, obj):
        """Hasta cuándo se puede responder por la asistencia (HU-21). Se abre a la hora de inicio."""
        return serializers.DateTimeField().to_representation(window_closes_at(self.context['posts'][obj.post_id]))

    def get_timeline(self, obj):
        timelines = self.context.get('timelines') or {}
        return timelines.get(str(obj.pk))

    def get_payment_required(self, obj) -> bool:
        """Para el aprendiz real que aún no pagó: no hay calendario ni chat (ver payments/guard.py).

        Con `payment_pending` en el contexto (lo llena la vista, en una consulta) no hay consultas extra.
        """
        pending = self.context.get('payment_pending')
        if pending is None:
            pending = payment_pending_ids([obj.pk], self.context['request'].user)
        return obj.pk in pending

    def get_my_review(self, obj):
        """Mi reseña de esta tutoría, si ya la escribí (se precarga en la vista, sin consulta extra)."""
        mine = getattr(obj, 'my_reviews', None)
        return MyReviewSerializer(mine[0]).data if mine else None

    def get_i_confirmed(self, obj) -> bool:
        return self._me(obj).confirmed_at is not None

    def _me(self, obj):
        return next(p for p in obj.participants.all() if p.account_id == self.context['request'].user.pk)

    def get_my_role(self, obj):
        return self._me(obj).role

    def get_post(self, obj):
        return PostViewSerializer(self.context['posts'][obj.post_id]).data

    def get_counterparts(self, obj):
        """Con quién es la tutoría. El correo y el teléfono solo se comparten entre participantes (Ley 1581)."""
        me = self._me(obj)
        others = [p for p in obj.participants.all() if p.account_id != me.account_id
                  and (me.role == SessionParticipant.Role.TUTOR or p.role == SessionParticipant.Role.TUTOR)]
        scheduled = obj.status == TutoringSession.Status.SCHEDULED
        # Lo que yo respondí de la asistencia de cada uno (None si todavía no respondí).
        mine = {r.attendee_id: r.attended for r in self._attendance(obj) if r.reporter_id == me.account_id}
        # El teléfono solo aparece en tutorías programadas (confirmadas), nunca en las realizadas o canceladas.
        return [{**PublicAccountSerializer(p.account).data, 'institutional_email': p.account.email,
                 'attended': mine.get(p.account_id),
                 **({'phone': p.account.phone} if scheduled else {})} for p in others]


class SyntheticDataSerializer(serializers.Serializer):
    """Estado de los datos demo. `enabled` es el único campo que se escribe (PATCH)."""
    enabled = serializers.BooleanField()
    demo_accounts = serializers.IntegerField(read_only=True)
    demo_posts = serializers.IntegerField(read_only=True)


class MessageViewSerializer(serializers.ModelSerializer):
    id = serializers.CharField(read_only=True)
    session_id = serializers.CharField()
    sender_id = serializers.CharField()
    sender_name = serializers.CharField(source='sender.full_name')
    mine = serializers.SerializerMethodField()

    class Meta:
        model = SessionMessage
        fields = ['id', 'session_id', 'sender_id', 'sender_name', 'mine', 'body', 'was_filtered', 'created_at']

    def get_mine(self, obj) -> bool:
        return obj.sender_id == self.context['request'].user.pk


class WaitlistViewSerializer(serializers.ModelSerializer):
    id = serializers.CharField(read_only=True)
    post_id = serializers.CharField()
    post = serializers.SerializerMethodField()
    position = serializers.SerializerMethodField()

    class Meta:
        model = WaitlistEntry
        fields = ['id', 'post_id', 'status', 'position', 'created_at', 'resolved_at', 'post']

    def get_post(self, obj):
        return PostViewSerializer(self.context['posts'][obj.post_id]).data

    def get_position(self, obj):
        """Lugar en la fila (1 = el siguiente). Solo mientras espera."""
        if obj.status != WaitlistEntry.Status.WAITING:
            return None
        return WaitlistEntry.objects.filter(
            post_id=obj.post_id, status=WaitlistEntry.Status.WAITING, id__lte=obj.id).count()
