from rest_framework import serializers

from .models import Review


def short_name(full_name: str) -> str:
    """"Laura Gómez Pérez" → "Laura G." Las reseñas públicas no muestran el nombre completo."""
    parts = full_name.split()
    if not parts:
        return 'Estudiante'
    return parts[0] if len(parts) == 1 else f'{parts[0]} {parts[1][0]}.'


class ReviewInputSerializer(serializers.Serializer):
    rating = serializers.IntegerField(min_value=1, max_value=5, error_messages={
        'min_value': 'La calificación debe ser de 1 a 5.', 'max_value': 'La calificación debe ser de 1 a 5.',
        'invalid': 'La calificación debe ser un número entero de 1 a 5.', 'required': 'Elige una calificación de 1 a 5.'})
    comment = serializers.CharField(max_length=500, required=False, allow_blank=True, default='')


class ReviewViewSerializer(serializers.ModelSerializer):
    """Reseña pública: sin datos de contacto y con el nombre abreviado."""
    id = serializers.CharField(read_only=True)
    session_id = serializers.CharField()
    reviewer_name = serializers.SerializerMethodField()

    class Meta:
        model = Review
        fields = ['id', 'session_id', 'rating', 'comment', 'reviewer_name', 'created_at']

    def get_reviewer_name(self, obj) -> str:
        return short_name(obj.reviewer.full_name)


class MyReviewSerializer(serializers.ModelSerializer):
    """La reseña propia, tal como la ve quien la escribió (incluye si fue ocultada)."""
    id = serializers.CharField(read_only=True)

    class Meta:
        model = Review
        fields = ['id', 'rating', 'comment', 'status', 'created_at']


class AdminReviewSerializer(serializers.ModelSerializer):
    id = serializers.CharField(read_only=True)
    session_id = serializers.CharField()
    reviewer = serializers.CharField(source='reviewer.full_name')
    tutor = serializers.CharField(source='tutor.full_name')
    tutor_id = serializers.CharField()
    post_title = serializers.CharField(source='session.post.title')
    moderated_by = serializers.SerializerMethodField()

    class Meta:
        model = Review
        fields = ['id', 'session_id', 'post_title', 'reviewer', 'tutor', 'tutor_id', 'rating', 'comment', 'status',
                  'moderation_reason', 'moderated_by', 'moderated_at', 'created_at']

    def get_moderated_by(self, obj):
        return obj.moderated_by.full_name if obj.moderated_by else None
