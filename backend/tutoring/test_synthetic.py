"""Endpoint de administración de datos sintéticos: /api/admin/synthetic-data/."""
from datetime import timedelta

from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APITestCase

from accounts.models import Account
from catalog.models import Category, Subject
from tutoring.models import Post

from . import synthetic

URL = '/api/admin/synthetic-data/'
# Publicaciones demo de seed_demo sin la cuenta real de Camilo. Son 19: 11 de la cartelera general, 6 de Valeria
# (4 realizadas, 1 abierta y 1 solicitud abierta propia), más 2 solicitudes directas de Andrés y Laura hacia Valeria.
# Con Camilo se suman 2 solicitudes directas que apuntan a él (ver test_seed_volume y test_camilo_profile).
DEMO_ACCOUNTS = 12
DEMO_POSTS = 19


class SyntheticDataTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.admin = Account.objects.create(username='admin@unal.edu.co', email='admin@unal.edu.co',
                                            full_name='Admin', is_admin=True, is_local_admin=True)
        self.real = Account.objects.create(username='real@unal.edu.co', email='real@unal.edu.co',
                                           full_name='Persona Real')

    def as_user(self, account):
        self.client.force_authenticate(account)
        return self.client

    def test_anonymous_gets_401(self):
        self.assertEqual(self.client.get(URL).status_code, 401)
        self.assertEqual(self.client.patch(URL, {'enabled': True}, format='json').status_code, 401)

    def test_non_admin_gets_403(self):
        self.assertEqual(self.as_user(self.real).get(URL).status_code, 403)
        self.assertEqual(self.as_user(self.real).patch(URL, {'enabled': True}, format='json').status_code, 403)
        self.assertFalse(Account.objects.filter(email__startswith='demo.').exists())

    def test_admin_enables_and_demo_data_appears(self):
        r = self.as_user(self.admin).patch(URL, {'enabled': True}, format='json')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data, {'enabled': True, 'demo_accounts': DEMO_ACCOUNTS, 'demo_posts': DEMO_POSTS})
        self.assertEqual(self.as_user(self.admin).get(URL).data['enabled'], True)
        self.assertTrue(Post.objects.filter(author__email__startswith='demo.').exists())

    def test_enabling_twice_does_not_duplicate(self):
        self.as_user(self.admin).patch(URL, {'enabled': True}, format='json')
        r = self.as_user(self.admin).patch(URL, {'enabled': True}, format='json')
        self.assertEqual(r.data, {'enabled': True, 'demo_accounts': DEMO_ACCOUNTS, 'demo_posts': DEMO_POSTS})

    def test_admin_disables_and_real_accounts_survive(self):
        self.as_user(self.admin).patch(URL, {'enabled': True}, format='json')
        real_post = self.post_as(self.real)
        r = self.as_user(self.admin).patch(URL, {'enabled': False}, format='json')
        self.assertEqual(r.data, {'enabled': False, 'demo_accounts': 0, 'demo_posts': 0})
        self.assertFalse(Account.objects.filter(email__startswith='demo.').exists())
        self.assertTrue(Account.objects.filter(email='real@unal.edu.co').exists())
        self.assertTrue(Account.objects.filter(email='admin@unal.edu.co').exists())
        self.assertTrue(Post.objects.filter(pk=real_post.pk).exists())

    def test_disabling_without_demo_data_is_fine(self):
        r = self.as_user(self.admin).patch(URL, {'enabled': False}, format='json')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['enabled'], False)

    def test_real_post_aimed_at_demo_tutor_is_retired_not_deleted(self):
        synthetic.enable()
        demo_tutor = Account.objects.get(email='demo.vrojas@unal.edu.co')
        subject = Subject.objects.get(name='Programación')
        start = timezone.now() + timedelta(days=10)
        post = Post.objects.create(author=self.real, type='REQUEST', subject=subject, title='Pedido real',
                                   modality='VIRTUAL', price=1000, starts_at=start,
                                   ends_at=start + timedelta(hours=1), target_tutor=demo_tutor)
        self.as_user(self.admin).patch(URL, {'enabled': False}, format='json')
        post.refresh_from_db()
        self.assertEqual(post.status, Post.Status.CANCELLED)
        self.assertIsNone(post.target_tutor)

    def test_invalid_body_is_400(self):
        r = self.as_user(self.admin).patch(URL, {}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.data['code'], 'INVALID')

    def post_as(self, account):
        category, _ = Category.objects.get_or_create(name='Académico')
        subject, _ = Subject.objects.get_or_create(category=category, name='Cálculo de prueba')
        start = timezone.now() + timedelta(days=10)
        return Post.objects.create(author=account, type='REQUEST', subject=subject, title='Pedido real',
                                   modality='VIRTUAL', price=1000, starts_at=start,
                                   ends_at=start + timedelta(hours=1))
