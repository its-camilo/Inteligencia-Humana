"""Candados de comandos programados (config/locks.py). Corre con: python manage.py test config"""
from django.core.cache import cache
from django.test import SimpleTestCase

from config.locks import try_management_lock


class ManagementLockTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def test_second_lock_fails_while_first_holds(self):
        self.assertTrue(try_management_lock('demo', ttl_seconds=60))
        self.assertFalse(try_management_lock('demo', ttl_seconds=60))

    def test_different_names_do_not_block_each_other(self):
        self.assertTrue(try_management_lock('a', ttl_seconds=60))
        self.assertTrue(try_management_lock('b', ttl_seconds=60))