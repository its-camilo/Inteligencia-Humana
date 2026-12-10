from django.contrib import admin

from .models import AssistantRequest


@admin.register(AssistantRequest)
class AssistantRequestAdmin(admin.ModelAdmin):
    list_display = ['created_at', 'account', 'kind', 'used_model']
    list_filter = ['kind', 'used_model']
