"""seed_demo: programa y semestre de Camilo y Valeria, y ningún teléfono sembrado.

Corre con: python manage.py test tutoring
"""
from django.core.cache import cache
from django.test import TestCase

from accounts.models import Account
from tutoring import synthetic


class SeedAcademicFieldsTests(TestCase):
    def setUp(self):
        cache.clear()
        self.camilo = Account.objects.create(username=synthetic.CAMILO_EMAIL, email=synthetic.CAMILO_EMAIL,
                                             full_name='Camilo', is_admin=True, is_local_admin=True)
        synthetic.enable()

    def test_camilo_has_program_and_semester_8(self):
        camilo = Account.objects.get(pk=self.camilo.pk)
        self.assertEqual(camilo.program, 'Ingeniería de Sistemas y Computación')
        self.assertEqual(camilo.semester, 8)

    def test_valeria_has_program_and_semester(self):
        valeria = Account.objects.get(email='demo.vrojas@unal.edu.co')
        self.assertEqual(valeria.program, 'Ingeniería de Sistemas y Computación')
        self.assertIsNotNone(valeria.semester)
        self.assertTrue(1 <= valeria.semester <= 20)

    def test_seed_stores_no_phone_numbers(self):
        self.assertEqual(Account.objects.exclude(phone='').count(), 0)
