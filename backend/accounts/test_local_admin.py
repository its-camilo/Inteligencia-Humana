"""Administrador local: ingreso con usuario y contraseña, permisos y fin del acceso demo de Valeria.

Corre con: python manage.py test accounts
"""
from io import StringIO
from unittest import mock

from django.core.cache import cache
from django.core.management import CommandError, call_command
from rest_framework.test import APITestCase

from accounts import services
from accounts.models import Account, AdminAuditLog
from config import testing
from config.errors import DomainError
from tutoring import synthetic

URL = '/api/auth/admin/'
PASSWORD = 'una-clave-larga-y-unica-1'


class LocalAdminLoginTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.admin, _ = services.create_local_admin('Admin', PASSWORD)

    def login(self, username='admin', password=PASSWORD):
        return self.client.post(URL, {'username': username, 'password': password}, format='json')

    def test_login_returns_tokens_that_work_as_admin(self):
        r = self.login()
        self.assertEqual(r.status_code, 200)
        self.assertEqual(set(r.data), {'access', 'refresh'})
        me = self.client.get('/api/accounts/me/', HTTP_AUTHORIZATION=f'Bearer {r.data["access"]}').data
        self.assertTrue(me['is_admin'])
        status = self.client.get('/api/admin/synthetic-data/', HTTP_AUTHORIZATION=f'Bearer {r.data["access"]}')
        self.assertEqual(status.status_code, 200)

    def test_username_is_stored_in_lowercase_with_an_internal_email(self):
        self.assertEqual(self.admin.username, 'admin')
        self.assertEqual(self.admin.email, 'admin@admin.local')

    def test_wrong_password_and_unknown_user_give_the_same_error(self):
        wrong = self.login(password='otra-clave-cualquiera')
        unknown = self.login(username='nadie')
        self.assertEqual(wrong.status_code, 401)
        self.assertEqual(wrong.data, unknown.data)
        self.assertEqual(wrong.data['code'], 'BAD_CREDENTIALS')
        self.assertNotIn('access', wrong.data)

    def test_blank_credentials_are_rejected(self):
        self.assertEqual(self.login(username='', password='').status_code, 401)

    def test_regular_account_cannot_use_this_login_even_with_a_password(self):
        user = testing.account('persona@unal.edu.co')
        user.set_password('clave-de-una-persona-1')
        user.save()
        r = self.login(username='persona@unal.edu.co', password='clave-de-una-persona-1')
        self.assertEqual(r.status_code, 401)

    def test_google_admin_without_local_flag_cannot_use_this_login(self):
        user = testing.account('jefe@unal.edu.co', is_admin=True)
        user.set_password('clave-de-una-persona-1')
        user.save()
        self.assertEqual(self.login(username='jefe@unal.edu.co', password='clave-de-una-persona-1').status_code, 401)

    def test_inactive_local_admin_cannot_log_in(self):
        Account.objects.filter(pk=self.admin.pk).update(is_active=False)
        self.assertEqual(self.login().status_code, 401)

    def test_local_admin_without_is_admin_flag_cannot_log_in(self):
        Account.objects.filter(pk=self.admin.pk).update(is_admin=False)
        self.assertEqual(self.login().status_code, 401)

    def test_login_is_audited(self):
        self.login()
        entry = AdminAuditLog.objects.get()
        self.assertEqual(entry.action, AdminAuditLog.Action.LOCAL_LOGIN)
        self.assertEqual(entry.actor, self.admin)

    def test_failed_login_is_not_audited(self):
        self.login(password='mala-clave-larga-1')
        self.assertFalse(AdminAuditLog.objects.exists())

    def test_repeated_attempts_are_throttled(self):
        codes = [self.login(password='mala-clave-larga-1').status_code for _ in range(12)]
        self.assertEqual(codes[:10], [401] * 10)
        self.assertEqual(codes[10], 429)
        self.assertEqual(self.login().status_code, 429)  # ni la clave correcta pasa mientras dure el bloqueo

    def test_failures_for_one_user_lock_it_even_if_the_ip_changes(self):
        for i in range(services.LOGIN_MAX_FAILURES):
            r = self.client.post(URL, {'username': 'admin', 'password': 'mala-clave-larga-1'}, format='json',
                                 HTTP_X_FORWARDED_FOR=f'10.0.0.{i}')
            self.assertEqual(r.status_code, 401)
        r = self.client.post(URL, {'username': 'admin', 'password': PASSWORD}, format='json',
                             HTTP_X_FORWARDED_FOR='10.9.9.9')
        self.assertEqual((r.status_code, r.data['code']), (429, 'TOO_MANY_ATTEMPTS'))
        self.assertFalse(AdminAuditLog.objects.exists())

    def test_lock_is_per_username_and_case_insensitive(self):
        for _ in range(services.LOGIN_MAX_FAILURES):
            self.login(username='ADMIN', password='mala-clave-larga-1')
        self.assertEqual(self.client.post(URL, {'username': 'admin', 'password': PASSWORD}, format='json',
                                          HTTP_X_FORWARDED_FOR='1.2.3.4').status_code, 429)
        other, _ = services.create_local_admin('otra', PASSWORD)
        self.assertEqual(self.client.post(URL, {'username': 'otra', 'password': PASSWORD}, format='json',
                                          HTTP_X_FORWARDED_FOR='1.2.3.5').status_code, 200)
        self.assertIsNotNone(other)

    def test_success_resets_the_failure_count(self):
        for _ in range(services.LOGIN_MAX_FAILURES - 1):
            self.client.post(URL, {'username': 'admin', 'password': 'mala-clave-larga-1'}, format='json',
                             HTTP_X_FORWARDED_FOR='7.7.7.7')
        self.assertEqual(self.client.post(URL, {'username': 'admin', 'password': PASSWORD}, format='json',
                                          HTTP_X_FORWARDED_FOR='7.7.7.8').status_code, 200)
        self.assertEqual(cache.get('admin-login-failures:admin'), None)

    def test_google_and_email_login_cannot_reach_the_local_admin(self):
        # El dominio exigido es @unal.edu.co: el correo interno del administrador local no sirve.
        with self.assertRaises(DomainError):
            services.start_sign_in('admin@admin.local')

    def test_only_post_is_allowed(self):
        self.assertEqual(self.client.get(URL).status_code, 405)


class AdminPermissionTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.admin, _ = services.create_local_admin('admin', PASSWORD)
        self.user = testing.account('persona@unal.edu.co')

    def test_admin_endpoints_reject_anonymous_and_regular_users(self):
        urls = ['/api/admin/synthetic-data/', '/api/admin/tutors/', '/api/admin/audit/', '/api/admin/metrics/',
                '/api/admin/payments/refunds/']
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 401, url)
        self.client.force_authenticate(self.user)
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 403, url)
        self.client.force_authenticate(self.admin)
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_local_admin_can_enter_the_django_admin_site(self):
        self.assertTrue(self.admin.is_staff and self.admin.is_superuser)

    def test_admin_account_has_no_public_profile(self):
        """/tutores/<id> no muestra la cuenta de administración como si fuera un tutor."""
        res = self.client.get(f'/api/accounts/{self.admin.pk}/')
        self.assertEqual(res.status_code, 404)
        # El front distingue "no existe" de "falló la carga" por este código.
        self.assertEqual(res.json()['code'], 'NOT_FOUND')
        self.assertEqual(self.client.get(f'/api/accounts/{self.user.pk}/').status_code, 200)


class CreateLocalAdminTests(APITestCase):
    def run_command(self, *args, env=None):
        out = StringIO()
        with mock.patch.dict('os.environ', env or {}, clear=False):
            call_command('create_local_admin', *args, stdout=out)
        return out.getvalue()

    def test_creates_from_environment_without_putting_the_password_in_arguments(self):
        out = self.run_command('--username', 'camilo', env={'LOCAL_ADMIN_PASSWORD': PASSWORD})
        self.assertIn('creado', out)
        account = Account.objects.get(username='camilo')
        self.assertTrue(account.check_password(PASSWORD))
        self.assertTrue(account.is_admin and account.is_local_admin)
        self.assertEqual(account.email, 'camilo@admin.local')

    def test_admin_gets_the_example_phone(self):
        self.run_command('--username', 'camilo', env={'LOCAL_ADMIN_PASSWORD': PASSWORD})
        self.assertEqual(Account.objects.get(username='camilo').phone, '300 123 4567')

    def test_running_again_rotates_the_password(self):
        self.run_command(env={'LOCAL_ADMIN_PASSWORD': PASSWORD})
        out = self.run_command(env={'LOCAL_ADMIN_PASSWORD': 'otra-clave-larga-2'})
        self.assertIn('actualizado', out)
        self.assertEqual(Account.objects.filter(is_local_admin=True).count(), 1)
        self.assertTrue(Account.objects.get(username='admin').check_password('otra-clave-larga-2'))

    def test_from_env_does_nothing_without_the_variable(self):
        with mock.patch.dict('os.environ', {}, clear=True):
            out = StringIO()
            call_command('create_local_admin', '--from-env', stdout=out)
        self.assertFalse(Account.objects.filter(is_local_admin=True).exists())
        self.assertIn('no se crea', out.getvalue())

    def test_short_password_is_refused(self):
        with self.assertRaises(CommandError):
            self.run_command(env={'LOCAL_ADMIN_PASSWORD': 'corta'})
        self.assertFalse(Account.objects.filter(is_local_admin=True).exists())

    def test_cannot_take_over_a_regular_account(self):
        testing.account('juan@unal.edu.co')
        Account.objects.filter(email='juan@unal.edu.co').update(username='juan')
        with self.assertRaises(CommandError):
            self.run_command('--username', 'juan', env={'LOCAL_ADMIN_PASSWORD': PASSWORD})
        self.assertFalse(Account.objects.get(username='juan').is_admin)

    def test_username_with_odd_characters_is_refused(self):
        with self.assertRaises(CommandError):
            self.run_command('--username', 'a b;c', env={'LOCAL_ADMIN_PASSWORD': PASSWORD})

    def test_password_is_prompted_when_not_in_environment(self):
        with mock.patch.dict('os.environ', {}, clear=True), \
                mock.patch('accounts.management.commands.create_local_admin.getpass', return_value=PASSWORD):
            call_command('create_local_admin', stdout=StringIO())
        self.assertTrue(Account.objects.get(username='admin').check_password(PASSWORD))

    def test_prompt_mismatch_is_refused(self):
        answers = iter([PASSWORD, 'distinta-clave-larga-3'])
        with mock.patch.dict('os.environ', {}, clear=True), \
                mock.patch('accounts.management.commands.create_local_admin.getpass', side_effect=lambda _: next(answers)):
            with self.assertRaises(CommandError):
                call_command('create_local_admin', stdout=StringIO())


class DemoAccessRemovedTests(APITestCase):
    """El botón y el endpoint "Entrar como Valeria" ya no existen; el seed y el interruptor siguen igual."""

    def setUp(self):
        cache.clear()

    def test_demo_endpoint_no_longer_exists_even_with_demo_data_enabled(self):
        synthetic.enable()
        for method in (self.client.post, self.client.get):
            self.assertEqual(method('/api/auth/demo/').status_code, 404)

    def test_demo_accounts_cannot_log_in_with_any_password(self):
        synthetic.enable()
        r = self.client.post(URL, {'username': 'demo.vrojas@unal.edu.co', 'password': ''}, format='json')
        self.assertEqual(r.status_code, 401)

    def test_seed_demo_still_creates_valeria_and_her_profile_is_approved(self):
        synthetic.enable()
        valeria = Account.objects.get(email='demo.vrojas@unal.edu.co')
        self.assertTrue(valeria.is_active_tutor)
        self.assertFalse(valeria.is_admin)

    def test_synthetic_toggle_still_works_for_the_local_admin_and_is_audited(self):
        admin, _ = services.create_local_admin('admin', PASSWORD)
        self.client.force_authenticate(admin)
        on = self.client.patch('/api/admin/synthetic-data/', {'enabled': True}, format='json')
        self.assertEqual((on.status_code, on.data['enabled']), (200, True))
        off = self.client.patch('/api/admin/synthetic-data/', {'enabled': False}, format='json')
        self.assertEqual((off.status_code, off.data['enabled']), (200, False))
        actions = list(AdminAuditLog.objects.order_by('id').values_list('action', flat=True))
        self.assertEqual(actions, ['SYNTHETIC_ENABLED', 'SYNTHETIC_DISABLED'])


class LocalAdminEmailUsernameTests(APITestCase):
    """El administrador local puede usar un correo como usuario (p. ej. admin@inteligenciahumana.co)."""
    EMAIL = 'admin@inteligenciahumana.co'

    def setUp(self):
        cache.clear()

    def login(self, username, password=PASSWORD):
        return self.client.post(URL, {'username': username, 'password': password}, format='json')

    def test_email_is_used_as_username_and_as_account_email(self):
        account, created = services.create_local_admin(self.EMAIL, PASSWORD)
        self.assertTrue(created)
        self.assertEqual((account.username, account.email), (self.EMAIL, self.EMAIL))
        self.assertTrue(account.is_admin and account.is_local_admin and account.is_staff and account.is_superuser)

    def test_email_is_stored_in_lowercase(self):
        account, _ = services.create_local_admin('  Admin@InteligenciaHumana.CO ', PASSWORD)
        self.assertEqual(account.username, self.EMAIL)
        self.assertEqual(account.email, self.EMAIL)

    def test_admin_logs_in_with_the_email_and_gets_admin_access(self):
        services.create_local_admin(self.EMAIL, PASSWORD)
        r = self.login(self.EMAIL)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(set(r.data), {'access', 'refresh'})
        status = self.client.get('/api/admin/synthetic-data/', HTTP_AUTHORIZATION=f'Bearer {r.data["access"]}')
        self.assertEqual(status.status_code, 200)

    def test_login_with_email_ignores_case(self):
        services.create_local_admin(self.EMAIL, PASSWORD)
        self.assertEqual(self.login('ADMIN@inteligenciahumana.co').status_code, 200)

    def test_wrong_password_with_email_is_rejected(self):
        services.create_local_admin(self.EMAIL, PASSWORD)
        self.assertEqual(self.login(self.EMAIL, 'otra-clave-cualquiera').status_code, 401)

    def test_rerunning_with_the_same_email_rotates_the_password(self):
        services.create_local_admin(self.EMAIL, PASSWORD)
        account, created = services.create_local_admin(self.EMAIL, 'otra-clave-larga-2')
        self.assertFalse(created)
        self.assertTrue(account.check_password('otra-clave-larga-2'))
        self.assertEqual(self.login(self.EMAIL, PASSWORD).status_code, 401)
        self.assertEqual(self.login(self.EMAIL, 'otra-clave-larga-2').status_code, 200)

    def test_email_cannot_take_over_a_regular_account(self):
        testing.account(self.EMAIL)  # cuenta normal con ese correo
        with self.assertRaises(DomainError) as ctx:
            services.create_local_admin(self.EMAIL, PASSWORD)
        self.assertEqual(ctx.exception.code, 'USERNAME_TAKEN')
        self.assertFalse(Account.objects.get(email=self.EMAIL).is_admin)

    def test_email_already_used_by_another_account_is_refused(self):
        other = testing.account('persona@unal.edu.co')
        Account.objects.filter(pk=other.pk).update(email=self.EMAIL)
        with self.assertRaises(DomainError):
            services.create_local_admin(self.EMAIL, PASSWORD)
        self.assertFalse(Account.objects.filter(is_local_admin=True).exists())

    def test_invalid_email_is_refused(self):
        for bad in ('admin@', '@inteligenciahumana.co', 'admin@@inteligenciahumana.co', 'admin inteligencia@x.co'):
            with self.subTest(bad=bad), self.assertRaises(DomainError):
                services.create_local_admin(bad, PASSWORD)
        self.assertFalse(Account.objects.filter(is_local_admin=True).exists())

    def test_email_longer_than_the_username_field_is_refused(self):
        long_email = 'a' * 140 + '@inteligenciahumana.co'
        with self.assertRaises(DomainError):
            services.create_local_admin(long_email, PASSWORD)

    def test_short_password_with_email_is_refused(self):
        with self.assertRaises(DomainError):
            services.create_local_admin(self.EMAIL, 'corta')
        self.assertFalse(Account.objects.filter(is_local_admin=True).exists())

    def test_command_accepts_an_email_as_username(self):
        out = StringIO()
        with mock.patch.dict('os.environ', {'LOCAL_ADMIN_PASSWORD': PASSWORD}, clear=False):
            call_command('create_local_admin', '--username', self.EMAIL, stdout=out)
        self.assertIn(f'Administrador local "{self.EMAIL}" creado.', out.getvalue())
        self.assertTrue(Account.objects.get(username=self.EMAIL).check_password(PASSWORD))

    def test_command_takes_the_email_from_local_admin_username_env(self):
        out = StringIO()
        env = {'LOCAL_ADMIN_PASSWORD': PASSWORD, 'LOCAL_ADMIN_USERNAME': self.EMAIL}
        with mock.patch.dict('os.environ', env, clear=False):
            call_command('create_local_admin', '--from-env', stdout=out)
        self.assertEqual(Account.objects.get(username=self.EMAIL).email, self.EMAIL)
