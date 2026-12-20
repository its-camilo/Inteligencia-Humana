"""Publicaciones, postulaciones y tutorías (modelo relacional del Workshop 2).

Una `Post` cubre los tres caminos de la plataforma:
- REQUEST abierta: un estudiante pide ayuda, los tutores se postulan y elige uno.
- REQUEST directa (`target_tutor`): se le pide a un tutor concreto, que acepta o rechaza.
- OFFER: un tutor publica una clase con cupo y los estudiantes se inscriben.
"""
from django.conf import settings
from django.db import models
from django.db.models import Count, Q

from catalog.models import Subject


class Post(models.Model):
    class Type(models.TextChoices):
        REQUEST = 'REQUEST', 'Solicitud'
        OFFER = 'OFFER', 'Oferta'

    class Modality(models.TextChoices):
        IN_PERSON = 'IN_PERSON', 'Presencial'
        VIRTUAL = 'VIRTUAL', 'Virtual'

    class Status(models.TextChoices):
        OPEN = 'OPEN', 'Abierta'
        FULL = 'FULL', 'Agendada o sin cupo'
        CANCELLED = 'CANCELLED', 'Retirada'
        EXPIRED = 'EXPIRED', 'Vencida'
        DECLINED = 'DECLINED', 'Rechazada por el tutor'

    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='posts')
    type = models.CharField(max_length=7, choices=Type.choices)
    subject = models.ForeignKey(Subject, on_delete=models.PROTECT)
    title = models.CharField(max_length=120)
    description = models.TextField(max_length=1000, blank=True)
    modality = models.CharField(max_length=9, choices=Modality.choices)
    place = models.CharField(max_length=150, blank=True)  # obligatorio si es presencial (BR-04)
    price = models.PositiveIntegerField(help_text='Pesos COP. Total de la sesión en solicitudes (BR-05), por persona en ofertas.')
    capacity = models.PositiveSmallIntegerField(default=1)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    status = models.CharField(max_length=9, choices=Status.choices, default=Status.OPEN)
    target_tutor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                     on_delete=models.CASCADE, related_name='direct_requests')
    published_at = models.DateTimeField(auto_now_add=True)
    cancelled_at = models.DateTimeField(null=True, blank=True, help_text='Cuándo la retiró su autor.')

    class Meta:
        verbose_name = 'publicación'
        verbose_name_plural = 'publicaciones'
        ordering = ['starts_at']
        indexes = [models.Index(fields=['status', 'starts_at'])]
        constraints = [
            models.CheckConstraint(condition=models.Q(ends_at__gt=models.F('starts_at')), name='post_end_after_start'),
        ]

    def __str__(self):
        return self.title


class PostResponse(models.Model):
    """Postulación de un tutor a una solicitud, o inscripción a una oferta."""

    class Status(models.TextChoices):
        # Pendiente: en una solicitud, el tutor postulado o aceptado. En una oferta no se usa.
        PENDING = 'PENDING', 'Pendiente'
        ACCEPTED = 'ACCEPTED', 'Aceptada'
        REJECTED = 'REJECTED', 'No elegida'
        WITHDRAWN = 'WITHDRAWN', 'Retirada'
        # Quedó sin efecto (datos legados de cupos apartados, liberados sin confirmar).
        RELEASED = 'RELEASED', 'Liberada'

    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name='responses')
    responder = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='responses')
    message = models.CharField(max_length=255, blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    responded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = 'postulación'
        verbose_name_plural = 'postulaciones'
        ordering = ['created_at']


class TutoringSession(models.Model):
    class Status(models.TextChoices):
        SCHEDULED = 'SCHEDULED', 'Programada'
        COMPLETED = 'COMPLETED', 'Realizada'
        CANCELLED = 'CANCELLED', 'Cancelada'

    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name='sessions')
    place_or_link = models.CharField(max_length=200, blank=True)
    class Completion(models.TextChoices):
        AUTO = 'AUTO', 'Automática, al pasar la hora de fin'
        CONFIRMED = 'CONFIRMED', 'Confirmada por tutor y aprendiz'

    status = models.CharField(max_length=9, choices=Status.choices, default=Status.SCHEDULED)
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True, help_text='Cuándo se canceló.')
    cancelled_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                     related_name='+', help_text='Quién canceló la tutoría (si se sabe).')
    # Cómo se cerró. Las reseñas pueden exigir CONFIRMED si quieren una prueba más fuerte que AUTO.
    completion = models.CharField(max_length=9, choices=Completion.choices, blank=True)

    class Meta:
        verbose_name = 'tutoría'


class SessionParticipant(models.Model):
    class Role(models.TextChoices):
        TUTOR = 'TUTOR', 'Tutor'
        LEARNER = 'LEARNER', 'Aprendiz'

    session = models.ForeignKey(TutoringSession, on_delete=models.CASCADE, related_name='participants')
    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='participations')
    role = models.CharField(max_length=7, choices=Role.choices)
    confirmed_at = models.DateTimeField(null=True, blank=True, help_text='Cuándo confirmó que la tutoría se realizó.')

    class Meta:
        verbose_name = 'participante'
        constraints = [models.UniqueConstraint(fields=['session', 'account'], name='one_role_per_session')]


class AttendanceReport(models.Model):
    """HU-21: lo que una parte dice de la asistencia de la otra en una tutoría. Reglas en attendance.py."""
    session = models.ForeignKey(TutoringSession, on_delete=models.CASCADE, related_name='attendance_reports')
    reporter = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+',
                                 help_text='Quién responde.')
    attendee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='attendance_reports',
                                 help_text='De quién se dice si asistió.')
    attended = models.BooleanField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'registro de asistencia'
        verbose_name_plural = 'registros de asistencia'
        # Cada persona responde una sola vez por cada otra persona de la tutoría.
        constraints = [models.UniqueConstraint(fields=['session', 'reporter', 'attendee'],
                                               name='one_attendance_report_per_pair')]
        indexes = [models.Index(fields=['attendee', 'attended'])]


class AttendanceAppeal(models.Model):
    """Apelación de una marca «no asistió» (issue #93, punto 2). Una sola por marca, dentro de 7 días.

    Quien recibió la marca (el `attendee` de la marca) la apela. Mientras está en revisión, o si el
    administrador la retiró, esa ausencia no cuenta para el bloqueo de RF-34 (ver attendance.py).
    """

    class Status(models.TextChoices):
        PENDING = 'PENDING', 'En revisión'
        UPHELD = 'UPHELD', 'Se mantiene la ausencia'
        REVOKED = 'REVOKED', 'Se retiró la ausencia'

    report = models.OneToOneField(AttendanceReport, on_delete=models.CASCADE, related_name='appeal')
    text = models.CharField(max_length=300, help_text='Por qué la marca no es correcta. Lo ve el administrador.')
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    resolved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name='+')
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolution_note = models.CharField(max_length=300, blank=True, help_text='Motivo de la decisión del administrador.')

    class Meta:
        verbose_name = 'apelación de asistencia'
        verbose_name_plural = 'apelaciones de asistencia'
        ordering = ['created_at', 'id']
        indexes = [models.Index(fields=['status', 'created_at'])]

    def __str__(self):
        return f'Apelación de la marca {self.report_id} ({self.status})'


class SessionMessage(models.Model):
    """Mensaje del chat de una tutoría. Solo lo ven sus participantes."""
    session = models.ForeignKey(TutoringSession, on_delete=models.CASCADE, related_name='messages')
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    body = models.CharField(max_length=500)  # ya sin datos sensibles (ver chat.py)
    was_filtered = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'mensaje'
        ordering = ['id']
        indexes = [models.Index(fields=['session', 'id'])]


class WaitlistEntry(models.Model):
    """Lugar en la fila de una oferta sin cupo. Si alguien libera un cupo, pasa el primero."""

    class Status(models.TextChoices):
        WAITING = 'WAITING', 'En espera'
        PROMOTED = 'PROMOTED', 'Obtuvo el cupo'
        SKIPPED = 'SKIPPED', 'Omitido por cruce de horario'
        LEFT = 'LEFT', 'Salió de la fila'

    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name='waitlist')
    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='waitlist_entries')
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.WAITING)
    created_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = 'lugar en la lista de espera'
        verbose_name_plural = 'lista de espera'
        ordering = ['created_at', 'id']
        constraints = [
            models.UniqueConstraint(fields=['post', 'account'], condition=models.Q(status='WAITING'),
                                    name='one_waiting_entry_per_post_account'),
        ]


class RescheduleProposal(models.Model):
    """Propuesta de nuevo horario para una tutoría. Solo cambia si la otra parte acepta."""

    class Status(models.TextChoices):
        PENDING = 'PENDING', 'Pendiente'
        ACCEPTED = 'ACCEPTED', 'Aceptada'
        REJECTED = 'REJECTED', 'Rechazada'
        CANCELLED = 'CANCELLED', 'Retirada'

    session = models.ForeignKey(TutoringSession, on_delete=models.CASCADE, related_name='reschedules')
    proposed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    new_starts_at = models.DateTimeField()
    new_ends_at = models.DateTimeField()
    status = models.CharField(max_length=9, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    responded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = 'propuesta de nuevo horario'
        verbose_name_plural = 'propuestas de nuevo horario'
        ordering = ['-id']
        constraints = [
            models.CheckConstraint(condition=models.Q(new_ends_at__gt=models.F('new_starts_at')),
                                   name='reschedule_end_after_start'),
            models.UniqueConstraint(fields=['session'], condition=models.Q(status='PENDING'),
                                    name='one_pending_reschedule_per_session'),
        ]


def completed_as_tutor() -> Count:
    """Anotación para querysets de Account: tutorías realizadas en las que participó como TUTOR.

    Se usa con `.annotate(completed_tutorings=completed_as_tutor())` para contar en una sola
    consulta (sin N+1). `distinct=True` evita contar de más si el queryset ya une otras tablas
    (materias o franjas) antes de anotar.
    """
    return Count('participations', distinct=True, filter=Q(
        participations__role=SessionParticipant.Role.TUTOR,
        participations__session__status=TutoringSession.Status.COMPLETED,
    ))
