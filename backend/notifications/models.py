"""Bandeja de salida (outbox) de correos de tutorías.

Cada fila es un correo que debe salir. Se escribe en la misma transacción que el hecho que lo causa
(agendar, cancelar), así nunca hay un correo sin hecho ni un hecho sin correo. Quien envía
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
        # Un aprendiz entregó su cupo: la tutoría sigue. Va a quien entregó y al tutor (payload `for`).
        SEAT_LEFT = 'SEAT_LEFT', 'Aviso de cupo entregado'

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


class InAppNotification(models.Model):
    """Aviso dentro de la app (centro de notificaciones). Distinto de `Notification`, que es el correo en cola.

    Se crea en la misma transacción que el hecho que lo causa. `dedupe_key` hace idempotente cada aviso:
    repetir el hecho (o el barrido de recordatorios) no crea un segundo aviso para la misma persona.
    """

    class Kind(models.TextChoices):
        REQUEST_RECEIVED = 'REQUEST_RECEIVED', 'Solicitud directa recibida'
        APPLICATION_RECEIVED = 'APPLICATION_RECEIVED', 'Postulación recibida'
        SEAT_TAKEN = 'SEAT_TAKEN', 'Cupo tomado en tu clase'
        REQUEST_ACCEPTED = 'REQUEST_ACCEPTED', 'Solicitud aceptada'
        REQUEST_DECLINED = 'REQUEST_DECLINED', 'Solicitud rechazada'
        APPLICATION_ACCEPTED = 'APPLICATION_ACCEPTED', 'Postulación aceptada'
        APPLICATION_NOT_CHOSEN = 'APPLICATION_NOT_CHOSEN', 'Postulación no elegida'
        WAITLIST_PROMOTED = 'WAITLIST_PROMOTED', 'Cupo obtenido desde la lista de espera'
        SESSION_CANCELLED = 'SESSION_CANCELLED', 'Tutoría cancelada'
        LEARNER_LEFT = 'LEARNER_LEFT', 'Un aprendiz entregó su cupo'
        SESSION_RESCHEDULED = 'SESSION_RESCHEDULED', 'Nuevo horario'
        REMINDER_24H = 'REMINDER_24H', 'Recordatorio 24 horas antes'
        REMINDER_1H = 'REMINDER_1H', 'Recordatorio 1 hora antes'
        PAYOUT_RECEIVED = 'PAYOUT_RECEIVED', 'Solicitud de pago recibida'
        PAYOUT_IN_REVIEW = 'PAYOUT_IN_REVIEW', 'Solicitud de pago en revisión'
        PAYOUT_APPROVED = 'PAYOUT_APPROVED', 'Solicitud de pago aprobada'
        PAYOUT_REJECTED = 'PAYOUT_REJECTED', 'Solicitud de pago rechazada'
        PAYOUT_SENT = 'PAYOUT_SENT', 'Pago enviado'
        OPINION_REQUESTED = 'OPINION_REQUESTED', 'Falta tu opinión de una tutoría'
        ATTENDANCE_APPEAL_FILED = 'ATTENDANCE_APPEAL_FILED', 'Apelaron una marca de inasistencia'
        ATTENDANCE_APPEAL_RESOLVED = 'ATTENDANCE_APPEAL_RESOLVED', 'Decisión sobre una apelación de asistencia'
        SEAT_REFUND_PENDING = 'SEAT_REFUND_PENDING', 'Pago por devolver: no se confirmó el cupo'

    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='inbox')
    kind = models.CharField(max_length=32, choices=Kind.choices)
    title = models.CharField(max_length=120)
    body = models.CharField(max_length=300, blank=True)
    link = models.CharField(max_length=120, blank=True, help_text='Ruta del front a la que lleva el aviso.')
    dedupe_key = models.CharField(max_length=80)
    read_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'aviso en la app'
        verbose_name_plural = 'avisos en la app'
        ordering = ['-id']
        indexes = [models.Index(fields=['recipient', 'read_at'])]
        constraints = [
            models.UniqueConstraint(fields=['recipient', 'dedupe_key'], name='one_inbox_item_per_key'),
        ]

    def __str__(self):
        return f'{self.kind} → {self.recipient_id} ({"leído" if self.read_at else "sin leer"})'
