from django.contrib import admin, messages
from django.utils import timezone

from accounts import audit
from accounts.models import AdminAuditLog
from config.cache import invalidate_public

from .models import Review

REASON = 'Ocultada desde el panel de Django.'


@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    """Moderación: ocultar o restaurar con las acciones de la lista. El contenido no se edita."""
    list_display = ('id', 'tutor', 'reviewer', 'rating', 'short_comment', 'status', 'created_at')
    list_filter = ('status', 'rating')
    search_fields = ('tutor__full_name', 'reviewer__full_name', 'comment')
    readonly_fields = ('session', 'reviewer', 'tutor', 'rating', 'comment', 'moderated_by', 'moderated_at', 'created_at')
    actions = ['hide_selected', 'restore_selected']

    def has_add_permission(self, request):
        return False

    @admin.display(description='comentario')
    def short_comment(self, obj):
        return obj.comment[:60]

    def _set(self, request, queryset, hide: bool):
        rows = list(queryset.select_related('reviewer', 'tutor'))
        queryset.update(status=Review.Status.HIDDEN if hide else Review.Status.VISIBLE,
                        moderation_reason=REASON if hide else '', moderated_by=request.user, moderated_at=timezone.now())
        for review in rows:
            audit.record(request.user, AdminAuditLog.Action.REVIEW_HIDDEN if hide else AdminAuditLog.Action.REVIEW_RESTORED,
                         target_type='review', target_id=review.pk,
                         target_label=f'{review.rating}★ de {review.reviewer.full_name} a {review.tutor.full_name}',
                         detail=REASON if hide else '')
        invalidate_public()
        self.message_user(request, f'{len(rows)} reseña(s) {"ocultada(s)" if hide else "restaurada(s)"}.', messages.SUCCESS)

    @admin.action(description='Ocultar reseñas seleccionadas')
    def hide_selected(self, request, queryset):
        self._set(request, queryset, True)

    @admin.action(description='Restaurar reseñas seleccionadas')
    def restore_selected(self, request, queryset):
        self._set(request, queryset, False)
