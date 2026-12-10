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


class AssistantProposal(models.Model):
    """Acción que el asistente propuso y la persona puede confirmar o cancelar.

    Guarda la acción y sus argumentos tal como se mostraron en la tarjeta. Confirmar no recibe datos del
    navegador: ejecuta lo que está aquí, revalidado por los servicios. `result` guarda la respuesta de la
    primera ejecución, así confirmar otra vez no repite la acción (idempotencia).
    """

    class Status(models.TextChoices):
        PENDING = 'PENDING', 'Esperando confirmación'
        DONE = 'DONE', 'Confirmada'
        CANCELLED = 'CANCELLED', 'Cancelada'
        EXPIRED = 'EXPIRED', 'Venció'

    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    action = models.CharField(max_length=32)
    payload = models.JSONField(default=dict)
    card = models.JSONField(default=dict)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    result = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = 'propuesta del asistente'
        verbose_name_plural = 'propuestas del asistente'
        indexes = [models.Index(fields=['account', 'status'])]
