from django.apps import AppConfig


class CatalogConfig(AppConfig):
    name = 'catalog'
    verbose_name = 'Catálogo de materias'

    def ready(self) -> None:
        from django.db.models.signals import post_delete, post_save

        from config.cache import invalidate_catalog

        from .models import Category, Subject

        def _invalidate(**_kwargs) -> None:
            invalidate_catalog()

        for model in (Category, Subject):
            post_save.connect(_invalidate, sender=model)
            post_delete.connect(_invalidate, sender=model)
