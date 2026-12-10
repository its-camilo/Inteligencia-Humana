"""Reseñas de tutorías realizadas: un aprendiz califica al tutor (1 a 5) y puede dejar un comentario.

Una reseña por aprendiz y tutoría. Un administrador puede ocultarla (con motivo) y restaurarla;
las ocultas no cuentan en el promedio ni se muestran en el perfil del tutor.
"""
from django.conf import settings
from django.db import models

from tutoring.models import TutoringSession


class Review(models.Model):
    class Status(models.TextChoices):
        VISIBLE = 'VISIBLE', 'Visible'
        HIDDEN = 'HIDDEN', 'Oculta'

    session = models.ForeignKey(TutoringSession, on_delete=models.CASCADE, related_name='reviews')
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='reviews_written')
    tutor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='reviews_received')
    rating = models.PositiveSmallIntegerField(help_text='De 1 a 5 estrellas.')
    comment = models.CharField(max_length=500, blank=True)  # ya sin datos de contacto (ver services.py)
    status = models.CharField(max_length=7, choices=Status.choices, default=Status.VISIBLE)
    moderation_reason = models.CharField(max_length=300, blank=True, help_text='Por qué se ocultó. Queda en el registro.')
    moderated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                     related_name='+')
    moderated_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'reseña'
        verbose_name_plural = 'reseñas'
        ordering = ['-created_at', '-id']
        indexes = [models.Index(fields=['tutor', 'status'])]
        constraints = [
            models.UniqueConstraint(fields=['session', 'reviewer'], name='one_review_per_session_reviewer'),
            models.CheckConstraint(condition=models.Q(rating__gte=1, rating__lte=5), name='review_rating_1_to_5'),
        ]

    def __str__(self):
        return f'{self.rating}★ de {self.reviewer_id} a {self.tutor_id} ({self.status})'
