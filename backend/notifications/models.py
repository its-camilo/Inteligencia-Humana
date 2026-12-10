"""Bandeja de salida (outbox) de correos de tutorías.

Cada fila es un correo que debe salir. Se escribe en la misma transacción que el hecho que lo causa
(agendar, cancelar, reprogramar), así nunca hay un correo sin hecho ni un hecho sin correo. Quien envía
es `manage.py send_due_notifications`, no la petición web.
"""
from django.conf import settings
from django.db import models

from tutoring.models import TutoringSession


class Notification(models.Model):
    class Kind(models.TextChoices):
        CONFIRMATION = 'CONFIRMATION', 'Confirmación al agendar'
        REMINDER_24H = 'REMINDER_24H', 'Recordatorio 24 horas antes'
        REMINDER_1H = 'REMINDER_1H', 'Recordatorio 1 hora antes'
        CANCELLED = 'CANCELLED', 'Aviso de cancelación'
        RESCHEDULED = 'RESCHEDULED', 'Aviso de nuevo horario'

    class Status(models.TextChoices):
        PENDING = 'PENDING', 'En cola'
        SENDING = 'SENDING', 'Enviándose'
        SENT = 'SENT', 'Enviado'
        SKIPPED = 'SKIPPED', 'Descartado'  # ya no aplica: se canceló, cambió el horario o llegó tarde
        FAILED = 'FAILED', 'Falló'  # sin más reintentos

    session = models.ForeignKey(TutoringSession, on_delete=models.CASCADE, related_name='notifications')
    kind = models.CharField(max_length=12, choices=Kind.choices)
    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='notifications')
    to_email = models.EmailField()  # el correo de la cuenta cuando se encoló
    # Horario de la tutoría al que se refiere este correo. Hace que un cambio de horario genere correos nuevos.
    starts_at = models.DateTimeField()
    send_at = models.DateTimeField(help_text='Desde cuándo puede salir.')
    payload = models.JSONField(default=dict, blank=True, help_text='Datos extra, p. ej. el horario anterior.')
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.PENDING)
    attempts = models.PositiveSmallIntegerField(default=0)
    next_attempt_at = models.DateTimeField(null=True, blank=True)
    claimed_at = models.DateTimeField(null=True, blank=True)
    last_error = models.CharField(max_length=200, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    provider_message_id = models.CharField(max_length=80, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'correo'
        verbose_name_plural = 'correos'
        ordering = ['send_at', 'id']
        indexes = [models.Index(fields=['status', 'send_at'])]
        constraints = [
            # Idempotencia: la misma tutoría, tipo, persona y horario se encola una sola vez, pase lo que pase.
            models.UniqueConstraint(fields=['session', 'kind', 'recipient', 'starts_at'], name='one_notification_per_key'),
        ]

    def __str__(self):
        return f'{self.kind} → {self.to_email} ({self.status})'
