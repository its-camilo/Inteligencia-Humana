"""Pasos del entrypoint que deben funcionar sin DJANGO_SETTINGS_MODULE en el entorno del host."""
import os
import subprocess
import sys
from pathlib import Path

from django.test import SimpleTestCase

BACKEND_DIR = Path(__file__).resolve().parent.parent
MANAGE = BACKEND_DIR / 'manage.py'


class EntrypointCatalogStepTests(SimpleTestCase):
    def test_invalidate_catalog_via_manage_shell_without_settings_module_in_env(self):
        env = {k: v for k, v in os.environ.items() if k != 'DJANGO_SETTINGS_MODULE'}
        env['DB_ENGINE'] = 'sqlite'
        env['SECRET_KEY'] = 'test-entrypoint-secret-key'
        result = subprocess.run(
            [sys.executable, str(MANAGE), 'shell', '-c',
             'from config.cache import invalidate_catalog; invalidate_catalog()'],
            cwd=BACKEND_DIR,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)