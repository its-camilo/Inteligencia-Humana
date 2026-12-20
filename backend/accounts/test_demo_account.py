"""Cuenta de prueba prueba@unal.edu.co: entra por el ingreso local, sin privilegios de administración.

Corre con: DB_ENGINE=sqlite python manage.py test accounts.test_demo_account
"""
from io import StringIO
from unittest import mock

from django.core.cache import cache
from django.core.management import CommandError, call_command
from rest_framework.test import APITestCase

from accounts import services
from accounts.models import Account, AdminAuditLog, TutorProfile
from config import testing
from config.errors import DomainError

URL = '/api/auth/admin/'
DEMO_PASSWORD = 'clave-de-prueba-1'  # valor inventado para las pruebas; la real no va en el repo
ADMIN_PASSWORD = 'una-clave-larga-y-unica-1'


def ensure_catalog():
    """Las materias del perfil demo vienen del catálogo (en el seed lo carga loaddata)."""
    for name in ('Programación', 'Cálculo diferencial'):
        testing.subject(name)


class DemoLoginTests(APITestCase):
    def setUp(self):
        cache.clear()
        ensure_catalog()
        self.demo, _ = services.ensure_demo_account(DEMO_PASSWORD)
        self.admin, _ = services.create_local_admin('admin', ADMIN_PASSWORD)

    def login(self, username='prueba@unal.edu.co', password=DEMO_PASSWORD):
        return self.client.post(URL, {'username': username, 'password': password}, format='json')

    def test_demo_logs_in_through_the_local_login_and_gets_tokens(self):
        r = self.login()
        self.assertEqual(r.status_code, 200)
        self.assertEqual(set(r.data), {'access', 'refresh'})

    def test_demo_is_not_an_admin_and_gets_403_on_admin_endpoints(self):
        token = self.login().data['access']
        auth = {'HTTP_AUTHORIZATION': f'Bearer {token}'}
        me = self.client.get('/api/accounts/me/', **auth).data
        self.assertFalse(me['is_admin'])
        self.assertEqual(self.client.get('/api/admin/synthetic-data/', **auth).status_code, 403)
        self.assertEqual(self.client.get('/api/admin/tutors/', **auth).status_code, 403)

    def test_command_sets_the_example_phone_and_the_seed_does_not(self):
        self.assertEqual(self.demo.phone, '')  # ensure_demo_account sin teléfono, como el seed
        with mock.patch.dict('os.environ', {'DEMO_ACCOUNT_PASSWORD': DEMO_PASSWORD}, clear=False):
            call_command('create_demo_account', stdout=StringIO())
        self.demo.refresh_from_db()
        self.assertEqual(self.demo.phone, '300 123 4567')

    def test_demo_flags_are_all_false_except_the_demo_one(self):
        self.demo.refresh_from_db()
        self.assertTrue(self.demo.is_local_demo)
        self.assertFalse(self.demo.is_admin or self.demo.is_local_admin or self.demo.is_staff or self.demo.is_superuser)

    def test_wrong_password_gives_the_same_generic_error_as_an_unknown_user(self):
        wrong = self.login(password='otra-cosa')
        unknown = self.login(username='nadie@unal.edu.co')
        self.assertEqual((wrong.status_code, wrong.data['code']), (401, 'BAD_CREDENTIALS'))
        self.assertEqual(wrong.data, unknown.data)
        self.assertNotIn('access', wrong.data)

    def test_demo_is_throttled_like_the_admin(self):
        for _ in range(services.LOGIN_MAX_FAILURES):
            self.login(password='mala-clave')
        self.assertEqual(self.login().status_code, 429)  # ni la clave buena pasa mientras dure el bloqueo

    def test_demo_login_is_audited_as_demo_not_as_admin(self):
        self.login()
        entry = AdminAuditLog.objects.get()
        self.assertEqual((entry.action, entry.actor_id), (AdminAuditLog.Action.DEMO_LOGIN, self.demo.pk))

    def test_admin_login_is_still_audited_as_admin(self):
        self.client.post(URL, {'username': 'admin', 'password': ADMIN_PASSWORD}, format='json')
        self.assertEqual(AdminAuditLog.objects.get().action, AdminAuditLog.Action.LOCAL_LOGIN)

    def test_inactive_demo_cannot_log_in(self):
        Account.objects.filter(pk=self.demo.pk).update(is_active=False)
        self.assertEqual(self.login().status_code, 401)

    def test_a_demo_flagged_account_with_admin_rights_cannot_use_this_login(self):
        Account.objects.filter(pk=self.demo.pk).update(is_admin=True)
        self.assertEqual(self.login().status_code, 401)

    def test_a_regular_account_with_a_password_cannot_use_this_login(self):
        person = testing.account('persona@unal.edu.co')
        person.set_password(DEMO_PASSWORD)
        person.save()
        self.assertEqual(self.login(username='persona@unal.edu.co').status_code, 401)

    def test_demo_is_a_validated_tutor_with_a_full_profile(self):
        self.demo.refresh_from_db()
        self.assertTrue(self.demo.is_active_tutor)
        profile = TutorProfile.objects.get(account=self.demo)
        self.assertEqual(profile.approval_status, TutorProfile.Approval.APPROVED)
        self.assertEqual(sorted(profile.subjects.values_list('name', flat=True)), ['Cálculo diferencial', 'Programación'])
        self.assertEqual(profile.availability.count(), 7)
        self.assertTrue(self.demo.faculty and self.demo.program and self.demo.semester and profile.bio)


class DemoAccountCommandTests(APITestCase):
    def setUp(self):
        cache.clear()
        ensure_catalog()

    def run_command(self, *args, env=None, clear=False):
        out = StringIO()
        with mock.patch.dict('os.environ', env or {}, clear=clear):
            call_command('create_demo_account', *args, stdout=out)
        return out.getvalue()

    def test_creates_from_environment_and_accepts_the_short_password(self):
        out = self.run_command(env={'DEMO_ACCOUNT_PASSWORD': DEMO_PASSWORD})
        self.assertIn('creada', out)
        account = Account.objects.get(email='prueba@unal.edu.co')
        self.assertTrue(account.check_password(DEMO_PASSWORD))
        self.assertTrue(account.is_local_demo)
        self.assertFalse(account.is_admin or account.is_local_admin)

    def test_running_again_updates_the_password_without_duplicating(self):
        self.run_command(env={'DEMO_ACCOUNT_PASSWORD': DEMO_PASSWORD})
        out = self.run_command(env={'DEMO_ACCOUNT_PASSWORD': 'otra-7'})
        self.assertIn('actualizada', out)
        self.assertEqual(Account.objects.filter(email='prueba@unal.edu.co').count(), 1)
        self.assertTrue(Account.objects.get(email='prueba@unal.edu.co').check_password('otra-7'))

    def test_password_shorter_than_six_is_refused_for_the_demo(self):
        with self.assertRaises(CommandError):
            self.run_command(env={'DEMO_ACCOUNT_PASSWORD': 'corta'})
        self.assertFalse(Account.objects.filter(email='prueba@unal.edu.co').exists())

    def test_the_admin_minimum_of_twelve_is_unchanged(self):
        with self.assertRaises(DomainError):
            services.create_local_admin('admin', 'corta-7')  # 7 caracteres: el admin sigue exigiendo 12
        self.assertFalse(Account.objects.filter(is_local_admin=True).exists())

    def test_from_env_does_nothing_without_the_variable(self):
        out = self.run_command('--from-env', env={}, clear=True)
        self.assertIn('no se crea', out)
        self.assertFalse(Account.objects.filter(email='prueba@unal.edu.co').exists())

    def test_prompts_when_the_variable_is_missing_and_refuses_a_mismatch(self):
        answers = iter([DEMO_PASSWORD, 'distinta'])
        with mock.patch('accounts.management.commands.create_demo_account.getpass',
                        side_effect=lambda _: next(answers)):
            with self.assertRaises(CommandError):
                self.run_command(env={}, clear=True)

    def test_prompt_with_matching_answers_creates_the_account(self):
        answers = iter([DEMO_PASSWORD, DEMO_PASSWORD])
        with mock.patch('accounts.management.commands.create_demo_account.getpass',
                        side_effect=lambda _: next(answers)):
            self.run_command(env={}, clear=True)
        self.assertTrue(Account.objects.get(email='prueba@unal.edu.co').check_password(DEMO_PASSWORD))

    def test_refuses_to_turn_a_regular_account_into_the_demo(self):
        testing.account('prueba@unal.edu.co')
        with self.assertRaises(CommandError):
            self.run_command(env={'DEMO_ACCOUNT_PASSWORD': DEMO_PASSWORD})
        self.assertFalse(Account.objects.get(email='prueba@unal.edu.co').is_local_demo)

    def test_the_local_admin_path_refuses_to_take_over_the_demo_account(self):
        self.run_command(env={'DEMO_ACCOUNT_PASSWORD': DEMO_PASSWORD})
        with self.assertRaises(DomainError) as ctx:
            services.create_local_admin('prueba@unal.edu.co', ADMIN_PASSWORD)
        self.assertEqual(ctx.exception.code, 'USERNAME_TAKEN')
        self.assertFalse(Account.objects.get(email='prueba@unal.edu.co').is_admin)
