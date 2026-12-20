from django.contrib import admin

from .models import AttendanceReport, Post, PostResponse, SessionParticipant, TutoringSession


class ResponseInline(admin.TabularInline):
    model = PostResponse
    extra = 0


@admin.register(Post)
class PostAdmin(admin.ModelAdmin):
    list_display = ['title', 'type', 'author', 'subject', 'starts_at', 'status']
    list_filter = ['type', 'status', 'modality']
    search_fields = ['title', 'author__full_name']
    inlines = [ResponseInline]


class ParticipantInline(admin.TabularInline):
    model = SessionParticipant
    extra = 0


@admin.register(TutoringSession)
class SessionAdmin(admin.ModelAdmin):
    list_display = ['post', 'status', 'created_at']
    list_filter = ['status']
    inlines = [ParticipantInline]


@admin.register(AttendanceReport)
class AttendanceReportAdmin(admin.ModelAdmin):
    """HU-21 / RF-34: quién dijo qué de la asistencia. Sirve para revisar un caso antes de hablar con la persona."""
    list_display = ['session', 'reporter', 'attendee', 'attended', 'created_at']
    list_filter = ['attended']
    raw_id_fields = ['session', 'reporter', 'attendee']
