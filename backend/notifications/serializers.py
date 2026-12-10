from rest_framework import serializers

from .models import InAppNotification


class InAppNotificationSerializer(serializers.ModelSerializer):
    id = serializers.CharField(read_only=True)
    read = serializers.SerializerMethodField()

    class Meta:
        model = InAppNotification
        fields = ['id', 'kind', 'title', 'body', 'link', 'read', 'created_at']

    def get_read(self, obj) -> bool:
        return obj.read_at is not None
