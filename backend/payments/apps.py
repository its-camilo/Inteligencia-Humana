from django.apps import AppConfig


class PaymentsConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'payments'
    verbose_name = 'pagos'

    def ready(self):
        from . import receivers  # noqa: F401  (conecta los avisos de cancelación de tutoring)
