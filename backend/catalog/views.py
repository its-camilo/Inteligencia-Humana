from django.core.cache import cache
from django.utils.cache import patch_cache_control
from rest_framework import generics
from rest_framework.response import Response

from config.cache import CATALOG_CATEGORIES_KEY, CATALOG_SUBJECTS_KEY, CATALOG_TTL

from .models import Category, Subject
from .serializers import CategorySerializer, SubjectSerializer


class CachedCatalogList(generics.ListAPIView):
    """Catálogo público: una hora en el servidor y `Cache-Control: public` para el navegador."""
    pagination_class = None
    cache_key = ''

    def list(self, request, *args, **kwargs):
        data = cache.get_or_set(
            self.cache_key,
            lambda: list(self.get_serializer(self.get_queryset(), many=True).data),
            CATALOG_TTL,
        )
        response = Response(data)
        patch_cache_control(response, public=True, max_age=CATALOG_TTL)
        return response


class CategoryList(CachedCatalogList):
    queryset = Category.objects.all()
    serializer_class = CategorySerializer
    cache_key = CATALOG_CATEGORIES_KEY


class SubjectList(CachedCatalogList):
    queryset = Subject.objects.all()
    serializer_class = SubjectSerializer
    cache_key = CATALOG_SUBJECTS_KEY
