"""Pagos de tutorías con Wompi (una fila por intento de pago) y distribución manual a los tutores.
"""
import os
import uuid

from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.db import models
from django.utils.deconstruct import deconstructible

from tutoring.models import TutoringSession


@deconstructible(path='payments.models.EvidenceStorage')
class EvidenceStorage(FileSystemStorage):
    """Guarda evidencias en PAYOUT_EVIDENCE_ROOT, fuera de MEDIA_ROOT. Lee el ajuste en cada uso (tests y despliegue).

    Sin `base_url`: no hay URL pública para estos archivos.
    """

    @property
    def base_location(self):
        return str(settings.PAYOUT_EVIDENCE_ROOT)

    @property
    def location(self):
        return os.path.abspath(self.base_location)

    @property
    def base_url(self):
        return None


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

    # Publicación que se paga. El cupo no se aparta: nada en tutoring cambia hasta que Wompi aprueba el pago.
    post = models.ForeignKey('tutoring.Post', on_delete=models.CASCADE, null=True, blank=True, related_name='payments')
    # Solicitud (tutor postulado o aceptado) que se paga. Vacía en ofertas hasta que el pago se confirma.
    response = models.ForeignKey('tutoring.PostResponse', on_delete=models.CASCADE, null=True, blank=True,
                                 related_name='payments')
    # Tutoría a la que pertenece. Vacía mientras el cupo no se ha confirmado.
    session = models.ForeignKey(TutoringSession, on_delete=models.CASCADE, null=True, blank=True,
                                related_name='payments')
    payer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='payments')
    reference = models.CharField(max_length=60, unique=True)  # la que se envía a Wompi
    amount_in_cents = models.BigIntegerField()
    currency = models.CharField(max_length=3, default='COP')
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.PENDING)
    wompi_transaction_id = models.CharField(max_length=60, blank=True, db_index=True)
    payment_method = models.CharField(max_length=30, blank=True)
    refund_status = models.CharField(max_length=10, choices=Refund.choices, default=Refund.NONE)
    refund_id = models.CharField(max_length=60, blank=True)
    refund_error = models.CharField(max_length=500, blank=True)  # motivo del último intento que no devolvió
    # Candado de devoluciones enviadas por Pagos a Terceros antes del 14 dic 2026 (ya no se crean nuevas).
    # Solo sirve para asociar el veredicto del webhook. No bloquea la devolución manual.
    # `refund_verdict` es el veredicto final de Wompi (CONFIRMED o FAILED).
    refund_dispersion_attempted_at = models.DateTimeField(null=True, blank=True)
    refund_verdict = models.CharField(max_length=10, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    refunded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = 'pago'
        ordering = ['-id']
        indexes = [models.Index(fields=['session', 'payer']), models.Index(fields=['response', 'payer']),
                   models.Index(fields=['post', 'payer'])]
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


# ---------- Distribución manual de pagos a tutores ----------

# Reparto de lo cobrado: el tutor recibe este porcentaje y la plataforma el resto. Decisión de Camilo, 14 dic 2026.
TUTOR_SHARE_PERCENT = 70


def tutor_share(collected: int) -> int:
    """Lo que recibe el tutor de `collected` pesos cobrados. Redondeo hacia abajo a pesos enteros: nunca se paga de más."""
    return collected * TUTOR_SHARE_PERCENT // 100


class PayoutRequest(models.Model):
    """Solicitud del tutor para recibir lo cobrado en una tutoría realizada.

    Pasa a revisión solo cuando están las dos evidencias: la solicitud del tutor (con fotos) y la opinión
    de cada estudiante que pagó. El administrador aprueba o rechaza a mano y, al dispersar, anota la fecha
    y la referencia de la transferencia. La plataforma se queda con el 30 % de lo cobrado: el tutor recibe
    `tutor_amount` (ver `payouts.tutor_share`).
    """

    class Status(models.TextChoices):
        PENDING_OPINIONS = 'PENDING_OPINIONS', 'Esperando opiniones de los estudiantes'
        IN_REVIEW = 'IN_REVIEW', 'En revisión del administrador'
        APPROVED = 'APPROVED', 'Aprobada, pendiente de envío'
        REJECTED = 'REJECTED', 'Rechazada'
        SENT = 'SENT', 'Pago enviado'

    session = models.OneToOneField(TutoringSession, on_delete=models.CASCADE, related_name='payout_request')
    tutor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='payout_requests')
    summary = models.TextField(max_length=1000, help_text='Qué se hizo en la práctica.')
    amount = models.PositiveIntegerField(help_text='Pesos COP cobrados a los estudiantes de esta tutoría.')
    tutor_amount = models.PositiveIntegerField(
        help_text='Pesos COP que recibe el tutor: 70 % de lo cobrado, redondeado hacia abajo.')
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING_OPINIONS)
    expected_reviewers = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True,
                                                related_name='payout_opinions_expected',
                                                help_text='Estudiantes que pagaron y deben dejar su opinión.')
    rejection_reason = models.CharField(max_length=300, blank=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name='+')
    reviewed_at = models.DateTimeField(null=True, blank=True)
    sent_on = models.DateField(null=True, blank=True, help_text='Fecha en que se hizo la transferencia.')
    transfer_reference = models.CharField(max_length=80, blank=True)
    sent_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                related_name='+')
    # Envío automático por Wompi (Pagos a Terceros). `dispersion_attempted_at` es el candado: una vez que se
    # intentó, nunca se vuelve a llamar a Wompi para esta solicitud. Si falla, `dispersion_error` guarda el motivo
    # y el envío queda para hacerse a mano.
    wompi_payout_id = models.CharField(max_length=40, blank=True)
    # Veredicto final que reportó Wompi por webhook (APPROVED, TOTAL_PAYMENT, FAILED, REJECTED...). Vacío hasta entonces.
    wompi_status = models.CharField(max_length=20, blank=True)
    dispersion_attempted_at = models.DateTimeField(null=True, blank=True)
    dispersion_error = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'solicitud de pago al tutor'
        verbose_name_plural = 'solicitudes de pago al tutor'
        ordering = ['-id']
        indexes = [models.Index(fields=['status', 'created_at'])]
        constraints = [
            models.CheckConstraint(condition=models.Q(amount__gt=0), name='payout_positive_amount'),
        ]

    def __str__(self):
        return f'Pago tutoría {self.session_id} ({self.status})'

    def save(self, *args, **kwargs):
        # Si quien crea la solicitud no indica el monto del tutor (ORM, comandos), se aplica el reparto de siempre.
        if self.tutor_amount is None:
            self.tutor_amount = tutor_share(self.amount)
        super().save(*args, **kwargs)


def evidence_upload_to(instance, filename: str) -> str:
    # El nombre original no llega a la ruta: solo se usa un UUID y la extensión ya validada.
    ext = os.path.splitext(filename)[1].lower()[:10]
    return f'{instance.payout_id}/{uuid.uuid4().hex}{ext}'


class PayoutEvidence(models.Model):
    class Kind(models.TextChoices):
        PHOTO = 'PHOTO', 'Foto'
        DOCUMENT = 'DOCUMENT', 'Documento (PDF)'

    payout = models.ForeignKey(PayoutRequest, on_delete=models.CASCADE, related_name='evidences')
    kind = models.CharField(max_length=8, choices=Kind.choices)
    file = models.FileField(upload_to=evidence_upload_to, storage=EvidenceStorage())
    original_name = models.CharField(max_length=120)
    content_type = models.CharField(max_length=30)
    size_bytes = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'evidencia de pago'
        verbose_name_plural = 'evidencias de pago'
        ordering = ['id']


class PayoutEmail(models.Model):
    """Correo de un cambio de estado de una solicitud de pago. Lo envía `send_payout_emails`."""

    class Status(models.TextChoices):
        PENDING = 'PENDING', 'En cola'
        SENDING = 'SENDING', 'Enviándose'
        SENT = 'SENT', 'Enviado'
        FAILED = 'FAILED', 'Falló'

    payout = models.ForeignKey(PayoutRequest, on_delete=models.CASCADE, related_name='emails')
    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    to_email = models.EmailField()
    subject = models.CharField(max_length=200)
    body = models.TextField()
    # Idempotencia: el mismo cambio de estado no encola dos correos para la misma persona.
    dedupe_key = models.CharField(max_length=120, unique=True)
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.PENDING)
    attempts = models.PositiveSmallIntegerField(default=0)
    last_error = models.CharField(max_length=200, blank=True)
    claimed_at = models.DateTimeField(null=True, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    provider_message_id = models.CharField(max_length=80, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'correo de pago'
        verbose_name_plural = 'correos de pago'
        ordering = ['id']
        indexes = [models.Index(fields=['status', 'created_at'])]
