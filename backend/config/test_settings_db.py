"""DATABASE_URL: cuándo se exige SSL (Neon sí; el Postgres interno de Docker no). Corre con: python manage.py test config"""
import importlib
import os
from unittest import mock

from django.test import SimpleTestCase

from config import settings as base

NEON = 'postgresql://u:p@ep-x-pooler.neon.tech/db'
INTERNAL = 'postgresql://ih:secreto@db:5432/inteligencia_humana'


def load(url: str, **env):
    """Recarga config.settings con esa DATABASE_URL y devuelve sus opciones de base de datos."""
    with mock.patch.dict(os.environ, {'DATABASE_URL': url, **env}):
        return importlib.reload(base).DATABASES['default']


class DatabaseSslTests(SimpleTestCase):
    def tearDown(self):
        importlib.reload(base)  # deja el módulo como lo dejó el entorno de pruebas

    def test_ssl_is_required_by_default(self):
        self.assertEqual(load(NEON)['OPTIONS']['sslmode'], 'require')

    def test_internal_postgres_can_turn_it_off_with_a_variable(self):
        options = load(INTERNAL, DATABASE_SSL_REQUIRE='false')['OPTIONS']
        self.assertNotEqual(options.get('sslmode'), 'require')

    def test_explicit_sslmode_in_the_url_wins(self):
        options = load(INTERNAL + '?sslmode=disable')['OPTIONS']
        self.assertEqual(options['sslmode'], 'disable')

    def test_neon_url_with_sslmode_require_keeps_it(self):
        self.assertEqual(load(NEON + '?sslmode=require')['OPTIONS']['sslmode'], 'require')

    def test_helper(self):
        self.assertTrue(base.database_ssl_required(NEON))
        self.assertFalse(base.database_ssl_required(NEON + '?sslmode=disable'))
        with mock.patch.dict(os.environ, {'DATABASE_SSL_REQUIRE': 'false'}):
            self.assertFalse(base.database_ssl_required(INTERNAL))
