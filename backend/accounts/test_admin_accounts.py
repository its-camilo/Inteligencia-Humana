"""Administración de cuentas (HU-18): listar, buscar y activar o desactivar.

Corre con: DB_ENGINE=sqlite python manage.py test accounts.test_admin_accounts
"""
from django.core.cache import cache
from rest_framework.test import APITestCase

from accounts import services
from accounts.models import Account, AdminAuditLog
from config import testing

PASSWORD = 'una-clave-larga-y-unica-1'


class AdminAccountsBase(APITestCase):
    def setUp(self):
        cache.clear()
        self.admin, _ = services.create_local_admin('admin', PASSWORD)
        self.learner = testing.account('ana@unal.edu.co', 'Ana Pérez')
        self.other = testing.account('beto@unal.edu.co', 'Beto Gómez')

    def as_admin(self):
        self.client.force_authenticate(Account.objects.get(pk=self.admin.pk))

    def toggle(self, account, active, **extra):
        return self.client.post(f'/api/admin/accounts/{account.pk}/active/', {'active': active, **extra}, format='json')


class AdminAccountsAccessTests(AdminAccountsBase):
    def test_anonymous_gets_401(self):
        self.assertEqual(self.client.get('/api/admin/accounts/').status_code, 401)
        self.assertEqual(self.toggle(self.learner, False).status_code, 401)

    def test_signed_in_without_admin_permission_gets_403(self):
        self.client.force_authenticate(self.learner)
        self.assertEqual(self.client.get('/api/admin/accounts/').status_code, 403)
        self.assertEqual(self.toggle(self.other, False).status_code, 403)
        self.assertTrue(Account.objects.get(pk=self.other.pk).is_active)

    def test_admin_flag_without_local_admin_is_not_enough(self):
        Account.objects.filter(pk=self.learner.pk).update(is_admin=True, is_local_admin=False)
        self.client.force_authenticate(Account.objects.get(pk=self.learner.pk))
        self.assertEqual(self.client.get('/api/admin/accounts/').status_code, 403)


class AdminAccountsListTests(AdminAccountsBase):
    def test_lists_accounts_with_tutor_status_and_protection(self):
        self.as_admin()
        rows = {r['id']: r for r in self.client.get('/api/admin/accounts/').data['results']}
        ana = rows[str(self.learner.pk)]
        self.assertEqual(set(ana), {
            'id', 'full_name', 'email', 'faculty', 'program', 'role', 'is_active', 'protected', 'tutor_status',
            'date_joined'})
        self.assertTrue(rows[str(self.admin.pk)]['protected'])
        self.assertFalse(ana['protected'])
        self.assertIsNone(ana['tutor_status'])

    def test_search_matches_name_and_email_without_accents_or_case(self):
        self.as_admin()
        by_name = self.client.get('/api/admin/accounts/', {'q': 'gomez'}).data
        self.assertEqual([r['email'] for r in by_name['results']], ['beto@unal.edu.co'])
        by_mail = self.client.get('/api/admin/accounts/', {'q': 'ANA@UNAL'}).data
        self.assertEqual([r['email'] for r in by_mail['results']], ['ana@unal.edu.co'])
        self.assertEqual(self.client.get('/api/admin/accounts/', {'q': 'nadie'}).data['count'], 0)

    def test_paginates_with_count(self):
        self.as_admin()
        page = self.client.get('/api/admin/accounts/', {'page': 1, 'page_size': 2}).data
        self.assertEqual(page['count'], 3)  # admin, ana y beto
        self.assertEqual(len(page['results']), 2)
        self.assertEqual(page['page_size'], 2)


class AdminAccountsToggleTests(AdminAccountsBase):
    def test_deactivates_and_records_the_audit_entry(self):
        self.as_admin()
        r = self.toggle(self.learner, False, reason='Reportes repetidos')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertFalse(r.data['is_active'])
        self.assertFalse(Account.objects.get(pk=self.learner.pk).is_active)
        entry = AdminAuditLog.objects.get(action=AdminAuditLog.Action.ACCOUNT_DEACTIVATED)
        self.assertEqual(entry.target_id, str(self.learner.pk))
        self.assertEqual(entry.detail, 'Reportes repetidos')
        self.assertIn('ana@unal.edu.co', entry.target_label)
        self.assertEqual(entry.actor_id, self.admin.pk)

    def test_reactivates_and_records_it(self):
        self.as_admin()
        self.toggle(self.learner, False)
        r = self.toggle(self.learner, True)
        self.assertTrue(r.data['is_active'])
        self.assertTrue(AdminAuditLog.objects.filter(action=AdminAuditLog.Action.ACCOUNT_ACTIVATED).exists())

    def test_same_state_twice_changes_nothing_and_writes_no_second_entry(self):
        self.as_admin()
        self.toggle(self.learner, False)
        self.assertEqual(self.toggle(self.learner, False).status_code, 200)
        self.assertEqual(AdminAuditLog.objects.filter(action=AdminAuditLog.Action.ACCOUNT_DEACTIVATED).count(), 1)

    def test_cannot_deactivate_own_account(self):
        self.as_admin()
        r = self.toggle(self.admin, False)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.data['code'], 'SELF')
        self.assertTrue(Account.objects.get(pk=self.admin.pk).is_active)

    def test_cannot_deactivate_another_administrator(self):
        other_admin, _ = services.create_local_admin('otro', PASSWORD)
        self.as_admin()
        r = self.toggle(other_admin, False)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.data['code'], 'PROTECTED')
        self.assertTrue(Account.objects.get(pk=other_admin.pk).is_active)

    def test_missing_active_flag_is_a_400(self):
        self.as_admin()
        r = self.client.post(f'/api/admin/accounts/{self.learner.pk}/active/', {}, format='json')
        self.assertEqual(r.status_code, 400)

    def test_unknown_account_is_404(self):
        self.as_admin()
        r = self.client.post('/api/admin/accounts/999999/active/', {'active': False}, format='json')
        self.assertEqual(r.status_code, 404)

    def test_deactivated_account_cannot_sign_in_again(self):
        self.as_admin()
        self.toggle(self.learner, False)
        with self.assertRaises(Exception) as ctx:
            services.start_sign_in('ana@unal.edu.co')
        self.assertEqual(getattr(ctx.exception, 'code', ''), 'INACTIVE')

    def test_deactivated_tutor_disappears_from_public_search(self):
        tutor = testing.tutor('tutora@unal.edu.co', name='Tutora Visible')
        self.assertIn('Tutora Visible', [t['full_name'] for t in self.client.get('/api/tutors/').data])
        self.as_admin()
        self.toggle(tutor, False)
        self.client.force_authenticate(None)
        self.assertNotIn('Tutora Visible', [t['full_name'] for t in self.client.get('/api/tutors/').data])
