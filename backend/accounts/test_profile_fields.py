"""Campos de perfil: programa, semestre y teléfono privado.

Corre con: python manage.py test accounts
"""
from django.core.cache import cache
from rest_framework.test import APITestCase

from accounts.models import Account, TutorProfile
from catalog.models import Category, Subject

PHONE = '+57 300 123 4567'


class ProfileFieldsTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.me = Account.objects.create(username='ana@unal.edu.co', email='ana@unal.edu.co',
                                         full_name='Ana Prueba', faculty='Ingeniería')
        self.client.force_authenticate(self.me)

    def patch(self, body):
        return self.client.patch('/api/accounts/me/', body, format='json')

    def test_user_can_save_program_semester_and_phone(self):
        r = self.patch({'program': 'Ingeniería de Sistemas y Computación', 'semester': 8, 'phone': PHONE})
        self.assertEqual(r.status_code, 200, r.data)
        self.me.refresh_from_db()
        self.assertEqual(self.me.program, 'Ingeniería de Sistemas y Computación')
        self.assertEqual(self.me.semester, 8)
        self.assertEqual(self.me.phone, PHONE)
        self.assertEqual(r.data['program'], 'Ingeniería de Sistemas y Computación')
        self.assertEqual(r.data['semester'], 8)
        self.assertEqual(r.data['phone'], PHONE)

    def test_semester_accepts_1_to_20_and_empty(self):
        for value in (1, 20, None):
            with self.subTest(semester=value):
                r = self.patch({'semester': value})
                self.assertEqual(r.status_code, 200, r.data)
                self.assertEqual(r.data['semester'], value)

    def test_semester_out_of_range_or_not_a_number_is_rejected(self):
        for value in (0, 21, -3, 'abc', 2.5):
            with self.subTest(semester=value):
                r = self.patch({'semester': value})
                self.assertEqual(r.status_code, 400)
                self.assertEqual(r.data['code'], 'INVALID')

    def test_phone_must_look_like_a_phone(self):
        for value in ('hola', '12', '3001234567abc'):
            with self.subTest(phone=value):
                r = self.patch({'phone': value})
                self.assertEqual(r.status_code, 400)
                self.assertEqual(r.data['code'], 'INVALID')

    def test_phone_is_required_when_saving(self):
        self.patch({'phone': PHONE})
        for value in ('', '   '):
            with self.subTest(phone=value):
                r = self.patch({'phone': value})
                self.assertEqual(r.status_code, 400)
                self.assertEqual(r.data['code'], 'INVALID')
                self.assertIn('Escribe tu teléfono', r.data['detail'])
        self.me.refresh_from_db()
        self.assertEqual(self.me.phone, PHONE)  # el intento vacío no borró el teléfono guardado

    def test_program_can_be_cleared_and_phone_stays_required(self):
        self.patch({'phone': PHONE, 'program': 'Física'})
        r = self.patch({'phone': PHONE, 'program': ''})
        self.assertEqual(r.status_code, 200, r.data)
        self.me.refresh_from_db()
        self.assertEqual((self.me.phone, self.me.program), (PHONE, ''))

    def test_account_without_phone_can_still_exist_and_save_other_fields(self):
        # Cuentas Google y seed nacen sin teléfono: el modelo lo permite; la obligación es al guardar perfil.
        self.assertEqual(self.me.phone, '')
        r = self.patch({'program': 'Física'})
        self.assertEqual(r.status_code, 200, r.data)

    def test_own_profile_shows_phone(self):
        self.patch({'phone': PHONE})
        self.assertEqual(self.client.get('/api/accounts/me/').data['phone'], PHONE)


class PhonePrivacyTests(APITestCase):
    """El teléfono no sale en ninguna vista pública: perfil, directorio ni cartelera."""

    def setUp(self):
        cache.clear()
        category = Category.objects.create(name='Académico')
        self.subject = Subject.objects.create(category=category, name='Programación')
        self.tutor = Account.objects.create(username='beto@unal.edu.co', email='beto@unal.edu.co',
                                            full_name='Beto Tutor', program='Ingeniería de Sistemas y Computación',
                                            semester=8, phone=PHONE)
        profile = TutorProfile.objects.create(approval_status='APPROVED', account=self.tutor, bio='Explico programación con ejemplos.',
                                              active=True)
        profile.subjects.set([self.subject])

    def test_public_profile_has_no_phone_but_shows_program_and_semester(self):
        data = self.client.get(f'/api/accounts/{self.tutor.pk}/').data
        self.assertNotIn('phone', data)
        self.assertNotIn(PHONE, str(data))
        self.assertEqual(data['program'], 'Ingeniería de Sistemas y Computación')
        self.assertEqual(data['semester'], 8)
        self.assertNotIn('institutional_email', data)

    def test_directory_has_no_phone_but_shows_program_and_semester(self):
        body = self.client.get('/api/tutors/').content.decode()
        self.assertNotIn(PHONE, body)
        self.assertNotIn('"phone"', body)
        tutor = self.client.get('/api/tutors/').data[0]
        self.assertEqual(tutor['program'], 'Ingeniería de Sistemas y Computación')
        self.assertEqual(tutor['semester'], 8)

    def test_post_author_has_no_phone(self):
        from datetime import timedelta
        from django.utils import timezone
        from tutoring.models import Post
        start = timezone.now() + timedelta(days=3)
        Post.objects.create(author=self.tutor, type=Post.Type.OFFER, subject=self.subject, title='Taller de Python',
                            modality=Post.Modality.VIRTUAL, price=10000, capacity=2,
                            starts_at=start, ends_at=start + timedelta(hours=1))
        body = self.client.get('/api/posts/').content.decode()
        self.assertIn('Beto Tutor', body)
        self.assertNotIn(PHONE, body)
        self.assertNotIn('"phone"', body)
