"""Pagos de tutorías con Wompi. Una fila por intento de pago de un aprendiz."""
from django.conf import settings
from django.db import models

from tutoring.models import TutoringSession


class Payment(models.Model):
    class Status(models.TextChoices):
        PENDING = 'PENDING', 'Pendiente'
        APPROVED = 'APPROVED', 'Aprobado'
        DECLINED = 'DECLINED', 'Rechazado'
        VOIDED = 'VOIDED', 'Anulado'
        ERROR = 'ERROR', 'Con error'

    class Refund(models.TextChoices):
        NONE = 'NONE', 'Sin reembolso'
        PENDING = 'PENDING', 'Por reembolsar'
        PROCESSING = 'PROCESSING', 'Reembolso en curso'
        REFUNDED = 'REFUNDED', 'Reembolsado'

    session = models.ForeignKey(TutoringSession, on_delete=models.CASCADE, related_name='payments')
    payer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='payments')
    reference = models.CharField(max_length=60, unique=True)  # la que se envía a Wompi
    amount_in_cents = models.BigIntegerField()
    currency = models.CharField(max_length=3, default='COP')
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.PENDING)
    wompi_transaction_id = models.CharField(max_length=60, blank=True, db_index=True)
    payment_method = models.CharField(max_length=30, blank=True)
    refund_status = models.CharField(max_length=10, choices=Refund.choices, default=Refund.NONE)
    refund_id = models.CharField(max_length=60, blank=True)
    refund_error = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    refunded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = 'pago'
        ordering = ['-id']
        indexes = [models.Index(fields=['session', 'payer'])]
        constraints = [
            models.CheckConstraint(condition=models.Q(amount_in_cents__gt=0), name='payment_positive_amount'),
            # Un solo cobro vigente por persona y tutoría. Un segundo APPROVED nace ya "por reembolsar".
            models.UniqueConstraint(fields=['session', 'payer'], name='one_live_approved_payment',
                                    condition=models.Q(status='APPROVED', refund_status='NONE')),
        ]

    def __str__(self):
        return f'{self.reference} {self.status}'

    @property
    def amount(self) -> int:
        """Pesos COP (el precio de la publicación es un entero en pesos)."""
        return self.amount_in_cents // 100
