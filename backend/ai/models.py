from django.conf import settings
from django.db import models


class AssistantRequest(models.Model):
    """Una consulta al asistente. No guarda el texto: solo sirve para el límite diario y para saber qué tanto se usa."""

    class Kind(models.TextChoices):
        SEARCH = 'SEARCH', 'Búsqueda en lenguaje natural'
        RECOMMEND = 'RECOMMEND', 'Recomendación de tutores'

    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    kind = models.CharField(max_length=9, choices=Kind.choices)
    used_model = models.BooleanField(default=False, help_text='Si se llamó al modelo externo (cuenta para el límite diario).')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'consulta al asistente'
        verbose_name_plural = 'consultas al asistente'
        indexes = [models.Index(fields=['account', 'used_model', 'created_at'])]
