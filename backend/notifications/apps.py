from django.apps import AppConfig


class NotificationsConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'notifications'
    verbose_name = 'correos'

    def ready(self):
        from . import receivers  # noqa: F401  (escucha agendado, cancelación y cambio de horario de tutoring)
