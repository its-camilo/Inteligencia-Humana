"""Ingreso, registro y marca de administración (is_admin).

Regla: solo el administrador local (is_local_admin) tiene is_admin. Ninguna cuenta de correo lo tiene,
ni siquiera si su correo aparece en la antigua lista ADMIN_EMAILS.
"""
from django.test import override_settings
from rest_framework.test import APITestCase

from accounts.models import Account
from accounts import services


@override_settings(ADMIN_EMAILS=['admin@unal.edu.co'], ALLOW_EMAIL_LOGIN=True)
class AdminFlagTests(APITestCase):
    def sign_in(self, email):
        return self.client.post('/api/auth/email/', {'email': email}, format='json')

    def test_listed_email_is_not_admin_on_sign_up(self):
        token = self.sign_in('admin@unal.edu.co').data['sign_up_token']
        r = self.client.post('/api/accounts/register/', {
            'sign_up_token': token, 'full_name': 'Admin Prueba', 'consent': True,
        }, format='json')
        self.assertEqual(r.status_code, 201)
        self.assertFalse(Account.objects.get(email='admin@unal.edu.co').is_admin)

    def test_regular_email_is_not_admin_on_sign_up(self):
        token = self.sign_in('ana@unal.edu.co').data['sign_up_token']
        self.client.post('/api/accounts/register/', {
            'sign_up_token': token, 'full_name': 'Ana Prueba', 'consent': True,
        }, format='json')
        self.assertFalse(Account.objects.get(email='ana@unal.edu.co').is_admin)

    def test_listed_email_is_not_promoted_on_sign_in(self):
        Account.objects.create(username='admin@unal.edu.co', email='admin@unal.edu.co', full_name='Admin',
                               is_admin=False)
        r = self.sign_in('admin@unal.edu.co')
        self.assertIn('access', r.data)
        self.assertFalse(Account.objects.get(email='admin@unal.edu.co').is_admin)

    def test_google_admin_loses_the_flag_on_sign_in(self):
        Account.objects.create(username='admin@unal.edu.co', email='admin@unal.edu.co', full_name='Admin',
                               is_admin=True)
        r = self.sign_in('admin@unal.edu.co')
        self.assertIn('access', r.data)
        self.assertFalse(Account.objects.get(email='admin@unal.edu.co').is_admin)

    def test_local_admin_keeps_the_flag_on_sign_in_by_email(self):
        # Un administrador local no entra con correo: su correo interno no es institucional.
        admin, _ = services.create_local_admin('admin', 'una-clave-larga-y-unica-1')
        Account.objects.filter(pk=admin.pk).update(email='admin@unal.edu.co')
        r = self.sign_in('admin@unal.edu.co')
        self.assertIn('access', r.data)
        admin.refresh_from_db()
        self.assertTrue(admin.is_admin and admin.is_local_admin)

    def test_is_admin_is_exposed_read_only_as_snake_case(self):
        Account.objects.create(username='admin@unal.edu.co', email='admin@unal.edu.co', full_name='Admin',
                               is_admin=True, is_local_admin=True)
        token = services.tokens_for(Account.objects.get(email='admin@unal.edu.co'))['access']
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token}')
        me = self.client.get('/api/accounts/me/').data
        self.assertIs(me['is_admin'], True)
        self.client.patch('/api/accounts/me/', {'is_admin': False}, format='json')
        self.assertTrue(Account.objects.get(email='admin@unal.edu.co').is_admin)

    def test_stale_is_admin_without_local_admin_has_no_admin_access(self):
        # Cuenta Google con `is_admin` viejo en BD: sin is_local_admin no ve Admin ni entra a la API admin.
        Account.objects.create(username='viejo@unal.edu.co', email='viejo@unal.edu.co', full_name='Viejo',
                               is_admin=True, is_local_admin=False)
        token = services.tokens_for(Account.objects.get(email='viejo@unal.edu.co'))['access']
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token}')
        self.assertIs(self.client.get('/api/accounts/me/').data['is_admin'], False)
        self.assertEqual(self.client.get('/api/admin/tutors/').status_code, 403)
