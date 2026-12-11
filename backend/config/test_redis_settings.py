"""Selección del backend de caché según REDIS_URL. Corre con: python manage.py test config"""
import importlib
import os
from unittest import mock

from django.test import SimpleTestCase

from config import settings as base


def load_caches(**env):
    with mock.patch.dict(os.environ, env, clear=False):
        return importlib.reload(base).CACHES['default']


class RedisCacheSettingsTests(SimpleTestCase):
    def tearDown(self):
        importlib.reload(base)

    def test_without_redis_url_uses_locmem(self):
        caches = load_caches(REDIS_URL='', DEBUG='true', SECRET_KEY='test-secret-key-for-unit-tests')
        self.assertIn('LocMemCache', caches['BACKEND'])

    def test_with_redis_url_uses_django_redis(self):
        url = 'redis://:secret@redis:6379/0'
        caches = load_caches(REDIS_URL=url, DEBUG='true', SECRET_KEY='test-secret-key-for-unit-tests')
        self.assertEqual(caches['BACKEND'], 'django_redis.cache.RedisCache')
        self.assertEqual(caches['LOCATION'], url)