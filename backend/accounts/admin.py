from django import forms
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.utils import timezone

from config.cache import invalidate_public

from . import audit
from .models import Account, AdminAuditLog, AvailabilitySlot, TutorProfile


@admin.register(Account)
class AccountAdmin(UserAdmin):
    list_display = ['email', 'full_name', 'faculty', 'active_role', 'is_active', 'is_admin', 'is_local_admin']
    search_fields = ['email', 'full_name']
    fieldsets = UserAdmin.fieldsets + (
        ('Plataforma', {'fields': ['full_name', 'faculty', 'active_role', 'interest_categories', 'data_consent_at', 'is_admin', 'is_local_admin']}),
    )


class SlotInline(admin.TabularInline):
    model = AvailabilitySlot
    extra = 0


class TutorProfileForm(forms.ModelForm):
    class Meta:
        model = TutorProfile
        fields = '__all__'

    def clean(self):
        data = super().clean()
        if data.get('approval_status') == TutorProfile.Approval.REJECTED and len((data.get('review_note') or '').strip()) < 5:
            raise forms.ValidationError('Para rechazar, escribe el motivo en "Review note" (mínimo 5 caracteres). El tutor lo verá.')
        return data


@admin.register(TutorProfile)
class TutorProfileAdmin(admin.ModelAdmin):
    """Revisar tutores desde aquí también queda en el registro de auditoría, igual que por la API."""
    form = TutorProfileForm
    list_display = ['account', 'active', 'approval_status']
    list_filter = ['approval_status', 'active']
    readonly_fields = ['reviewed_by', 'reviewed_at']
    inlines = [SlotInline]

    def save_model(self, request, obj, form, change):
        decided = change and 'approval_status' in form.changed_data and obj.approval_status != TutorProfile.Approval.PENDING
        if decided:
            obj.reviewed_by, obj.reviewed_at = request.user, timezone.now()
        super().save_model(request, obj, form, change)
        if decided:
            approved = obj.approval_status == TutorProfile.Approval.APPROVED
            audit.record_on_account(
                request.user, AdminAuditLog.Action.TUTOR_APPROVED if approved else AdminAuditLog.Action.TUTOR_REJECTED,
                obj.account, detail=obj.review_note)
            invalidate_public()


@admin.register(AdminAuditLog)
class AdminAuditLogAdmin(admin.ModelAdmin):
    """Solo lectura: un registro de auditoría no se crea, edita ni borra a mano."""
    list_display = ['created_at', 'actor_label', 'action', 'target_label']
    list_filter = ['action']
    search_fields = ['actor_label', 'target_label', 'detail']

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
