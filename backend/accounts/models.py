from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models

from catalog.models import Category, Subject

# Teléfono opcional: dígitos con prefijo + opcional, espacios, guiones o paréntesis.
PHONE_VALIDATOR = RegexValidator(
    regex=r'^\+?[0-9 ()-]{7,20}$',
    message='Escribe un teléfono válido, con 7 a 20 caracteres (dígitos, espacios, guiones o paréntesis).',
)


class Account(AbstractUser):
    """Cuenta institucional. Una por estudiante, aunque también sea tutor (BR-01).

    Se reutiliza el usuario de Django para tener admin, permisos y JWT gratis.
    `username` guarda el mismo correo; no hay contraseña propia (se entra con Google).
    """

    class Role(models.TextChoices):
        LEARNER = 'LEARNER', 'Aprendo'
        TUTOR = 'TUTOR', 'Enseño'

    email = models.EmailField(unique=True)
    full_name = models.CharField(max_length=120)
    faculty = models.CharField(max_length=80, blank=True)
    program = models.CharField(max_length=120, blank=True, help_text='Programa académico, p. ej. Ingeniería de Sistemas.')
    semester = models.PositiveSmallIntegerField(
        null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(20)],
        help_text='Semestre que cursa, de 1 a 20. Vacío si no lo indica.')
    # Privado: solo lo ve la propia persona y, en tutorías programadas, la contraparte.
    phone = models.CharField(max_length=30, blank=True, validators=[PHONE_VALIDATOR])
    active_role = models.CharField(max_length=7, choices=Role.choices, default=Role.LEARNER)
    interest_categories = models.ManyToManyField(Category, blank=True)
    data_consent_at = models.DateTimeField(null=True, blank=True)  # Ley 1581 de 2012
    is_admin = models.BooleanField(default=False, help_text='Puede activar datos sintéticos y otras tareas de administración.')
    is_local_admin = models.BooleanField(
        default=False,
        help_text='Administrador con usuario y contraseña propios (no entra con Google). Se crea con create_local_admin.')
    is_local_demo = models.BooleanField(
        default=False,
        help_text='Cuenta de prueba con usuario y contraseña, sin privilegios de administración. '
                  'Se crea con create_demo_account.')

    class Meta:
        verbose_name = 'cuenta'

    def __str__(self):
        return f'{self.full_name} <{self.email}>'

    @property
    def is_active_tutor(self) -> bool:
        profile = getattr(self, 'tutor_profile', None)
        return bool(profile and profile.active and profile.approval_status == TutorProfile.Approval.APPROVED)


class TutorProfile(models.Model):
    """Se activa sobre la misma cuenta (BR-02). Un administrador debe aprobarlo antes de que enseñe."""

    class Approval(models.TextChoices):
        PENDING = 'PENDING', 'En revisión'
        APPROVED = 'APPROVED', 'Aprobado'
        REJECTED = 'REJECTED', 'Rechazado'

    account = models.OneToOneField(Account, on_delete=models.CASCADE, related_name='tutor_profile')
    approval_status = models.CharField(max_length=8, choices=Approval.choices, default=Approval.PENDING)
    review_note = models.CharField(max_length=300, blank=True, help_text='Motivo de la decisión. Lo ve el tutor.')
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name='+')
    bio = models.TextField(max_length=600, blank=True)
    active = models.BooleanField(default=False)
    subjects = models.ManyToManyField(Subject, blank=True, related_name='tutors')

    class Meta:
        verbose_name = 'perfil de tutor'
        verbose_name_plural = 'perfiles de tutor'

    def __str__(self):
        return f'Tutor: {self.account.full_name}'


class AvailabilitySlot(models.Model):
    """Franja recurrente en la que el tutor da tutorías (HU-05).

    Se repite cada semana: un día de la semana (lunes a domingo) o todos los días (`weekday` vacío),
    entre una hora de inicio y una de fin en hora de Bogotá. Las tutorías concretas siguen siendo
    publicaciones con fecha; la franja solo dice cuándo se puede pedir una.
    """

    class Weekday(models.IntegerChoices):
        MONDAY = 0, 'Lunes'
        TUESDAY = 1, 'Martes'
        WEDNESDAY = 2, 'Miércoles'
        THURSDAY = 3, 'Jueves'
        FRIDAY = 4, 'Viernes'
        SATURDAY = 5, 'Sábado'
        SUNDAY = 6, 'Domingo'

    tutor_profile = models.ForeignKey(TutorProfile, on_delete=models.CASCADE, related_name='availability')
    weekday = models.PositiveSmallIntegerField(
        null=True, blank=True, choices=Weekday.choices,
        help_text='0 = lunes ... 6 = domingo. Vacío = todos los días.')
    start_time = models.TimeField()
    end_time = models.TimeField()

    class Meta:
        verbose_name = 'franja de disponibilidad'
        verbose_name_plural = 'franjas de disponibilidad'
        ordering = ['weekday', 'start_time']
        constraints = [
            models.CheckConstraint(condition=models.Q(end_time__gt=models.F('start_time')), name='slot_end_after_start'),
        ]

    def __str__(self):
        day = self.get_weekday_display() if self.weekday is not None else 'Todos los días'
        return f'{day}, {self.start_time:%H:%M}-{self.end_time:%H:%M}'


class AdminAuditLog(models.Model):
    """Registro de lo que hace un administrador: quién, qué, cuándo y sobre quién.

    No se edita ni se borra desde la API ni desde el admin de Django. `actor_label` y
    `target_label` guardan el texto de ese momento, así el registro sigue siendo legible
    aunque la cuenta cambie de nombre o se elimine.
    """

    class Action(models.TextChoices):
        LOCAL_LOGIN = 'LOCAL_LOGIN', 'Ingreso de administrador'
        DEMO_LOGIN = 'DEMO_LOGIN', 'Ingreso de cuenta de prueba'
        TUTOR_APPROVED = 'TUTOR_APPROVED', 'Aprobó un tutor'
        TUTOR_REJECTED = 'TUTOR_REJECTED', 'Rechazó un tutor'
        SYNTHETIC_ENABLED = 'SYNTHETIC_ENABLED', 'Activó los datos de prueba'
        SYNTHETIC_DISABLED = 'SYNTHETIC_DISABLED', 'Desactivó los datos de prueba'
        REFUND_MARKED = 'REFUND_MARKED', 'Marcó un reembolso como hecho'
        REVIEW_HIDDEN = 'REVIEW_HIDDEN', 'Ocultó una reseña'
        REVIEW_RESTORED = 'REVIEW_RESTORED', 'Restauró una reseña'
        PAYOUT_APPROVED = 'PAYOUT_APPROVED', 'Aprobó un pago a tutor'
        PAYOUT_REJECTED = 'PAYOUT_REJECTED', 'Rechazó un pago a tutor'
        PAYOUT_SENT = 'PAYOUT_SENT', 'Marcó un pago a tutor como enviado'
        ACCOUNT_ACTIVATED = 'ACCOUNT_ACTIVATED', 'Activó una cuenta'
        ACCOUNT_DEACTIVATED = 'ACCOUNT_DEACTIVATED', 'Desactivó una cuenta'
        SUBJECT_CREATED = 'SUBJECT_CREATED', 'Creó una materia'
        SUBJECT_UPDATED = 'SUBJECT_UPDATED', 'Editó una materia'
        SUBJECT_DELETED = 'SUBJECT_DELETED', 'Borró una materia'
        FUTURE_SESSIONS_CANCELLED = 'FUTURE_SESSIONS_CANCELLED', 'Canceló tutorías futuras de una cuenta que sale'
        ATTENDANCE_APPEAL_UPHELD = 'ATTENDANCE_APPEAL_UPHELD', 'Mantuvo una marca de inasistencia apelada'
        ATTENDANCE_APPEAL_REVOKED = 'ATTENDANCE_APPEAL_REVOKED', 'Retiró una marca de inasistencia apelada'

    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                              related_name='+')
    actor_label = models.CharField(max_length=160)
    action = models.CharField(max_length=32, choices=Action.choices)
    target_type = models.CharField(max_length=40, blank=True)
    target_id = models.CharField(max_length=40, blank=True)
    target_label = models.CharField(max_length=160, blank=True)
    detail = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'registro de auditoría'
        verbose_name_plural = 'registros de auditoría'
        ordering = ['-created_at', '-id']
        indexes = [models.Index(fields=['action', '-created_at'])]

    def __str__(self):
        return f'{self.actor_label}: {self.get_action_display()}'


class FavoriteTutor(models.Model):
    """Tutores que una persona sigue. Alimenta su lista de favoritos y las ofertas nuevas de esos tutores."""
    account = models.ForeignKey(Account, on_delete=models.CASCADE, related_name='favorite_tutors')
    tutor = models.ForeignKey(Account, on_delete=models.CASCADE, related_name='followers')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'tutor favorito'
        verbose_name_plural = 'tutores favoritos'
        ordering = ['-created_at', '-id']
        constraints = [
            models.UniqueConstraint(fields=['account', 'tutor'], name='one_favorite_per_tutor'),
            models.CheckConstraint(condition=~models.Q(account=models.F('tutor')), name='no_self_favorite'),
        ]
