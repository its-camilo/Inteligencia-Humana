from django.contrib import admin

from .models import InAppNotification, Notification


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    """Solo lectura: la cola se maneja con el comando send_due_notifications."""
    list_display = ('kind', 'to_email', 'status', 'send_at', 'attempts', 'sent_at', 'last_error')
    list_filter = ('status', 'kind')
    search_fields = ('to_email', 'session__post__title')
    date_hierarchy = 'send_at'

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(InAppNotification)
class InAppNotificationAdmin(admin.ModelAdmin):
    """Solo lectura: son avisos generados por la plataforma."""
    list_display = ('kind', 'recipient', 'title', 'read_at', 'created_at')
    list_filter = ('kind',)
    search_fields = ('recipient__email', 'title')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
