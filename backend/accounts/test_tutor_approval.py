"""Validación de tutores (pendiente / aprobado / rechazado) y registro de auditoría.

Corre con: python manage.py test accounts
"""
from datetime import timedelta

from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APITestCase

from accounts import services
from accounts.models import Account, AdminAuditLog, TutorProfile
from config import testing
from tutoring.models import Post

PASSWORD = 'una-clave-larga-y-unica-1'


class TutorApprovalBase(APITestCase):
    def setUp(self):
        cache.clear()
        self.admin, _ = services.create_local_admin('admin', PASSWORD)
        self.subject = testing.subject()
        self.person = testing.account('nuevo@unal.edu.co', 'Nuevo Tutor')

    def as_user(self, user):
        """Autentica con una copia fresca: en producción cada petición relee la cuenta de la base."""
        self.client.force_authenticate(Account.objects.get(pk=user.pk))

    def activate_profile(self, user=None, **extra):
        self.as_user(user or self.person)
        body = {'bio': 'Explico cálculo con ejercicios.', 'active': True, 'subject_ids': [self.subject.pk],
                'availability': [], **extra}
        r = self.client.put('/api/accounts/me/tutor-profile/', body, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        return r

    def post_offer(self, user):
        start = timezone.now() + timedelta(days=3)
        self.as_user(user)
        return self.client.post('/api/posts/', {
            'type': 'OFFER', 'subject_id': self.subject.pk, 'title': 'Clase de cálculo', 'modality': 'VIRTUAL',
            'price': 15000, 'capacity': 3, 'starts_at': start.isoformat(),
            'ends_at': (start + timedelta(hours=2)).isoformat()}, format='json')

    def review(self, action, account, reason=''):
        self.client.force_authenticate(self.admin)
        return self.client.post(f'/api/admin/tutors/{account.pk}/{action}/', {'reason': reason}, format='json')


class ApprovalFlowTests(TutorApprovalBase):
    def test_new_tutor_profile_starts_pending(self):
        r = self.activate_profile()
        self.assertEqual(r.data['tutor_profile']['approval_status'], 'PENDING')
        self.assertFalse(Account.objects.get(pk=self.person.pk).is_active_tutor)

    def test_pending_tutor_cannot_publish_an_offer(self):
        self.activate_profile()
        r = self.post_offer(self.person)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.data['code'], 'NOT_TUTOR')
        self.assertFalse(Post.objects.filter(author=self.person).exists())

    def test_rejected_tutor_cannot_publish_an_offer(self):
        self.activate_profile()
        self.review('reject', self.person, 'Falta información sobre tu experiencia.')
        self.assertEqual(self.post_offer(self.person).status_code, 400)

    def test_approved_tutor_can_publish_an_offer(self):
        self.activate_profile()
        self.assertEqual(self.review('approve', self.person).status_code, 200)
        self.assertEqual(self.post_offer(self.person).status_code, 201)

    def test_pending_tutor_does_not_appear_in_search_until_approved(self):
        self.activate_profile()
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get('/api/tutors/').data, [])
        self.review('approve', self.person)
        self.client.force_authenticate(None)
        self.assertEqual([t['id'] for t in self.client.get('/api/tutors/').data], [str(self.person.pk)])

    def test_pending_tutor_cannot_apply_to_requests_or_switch_to_tutor_role(self):
        self.activate_profile()
        r = self.client.patch('/api/accounts/me/', {'active_role': 'TUTOR'}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('en revisión', r.data['detail'])

    def test_approval_makes_the_role_switch_possible(self):
        self.activate_profile()
        self.review('approve', self.person)
        self.as_user(self.person)
        r = self.client.patch('/api/accounts/me/', {'active_role': 'TUTOR'}, format='json')
        self.assertEqual(r.status_code, 200)

    def test_rejection_requires_a_reason_and_changes_nothing_without_it(self):
        self.activate_profile()
        for reason in ('', '  ', 'no'):
            r = self.review('reject', self.person, reason)
            self.assertEqual((r.status_code, r.data['code']), (400, 'REASON_REQUIRED'))
        self.assertEqual(TutorProfile.objects.get().approval_status, 'PENDING')
        self.assertFalse(AdminAuditLog.objects.filter(action='TUTOR_REJECTED').exists())

    def test_tutor_sees_the_reason_but_the_public_does_not(self):
        self.activate_profile()
        self.review('reject', self.person, 'Falta información sobre tu experiencia.')
        self.as_user(self.person)
        mine = self.client.get('/api/accounts/me/').data['tutor_profile']
        self.assertEqual((mine['approval_status'], mine['review_note']),
                         ('REJECTED', 'Falta información sobre tu experiencia.'))
        self.client.force_authenticate(None)
        public = self.client.get(f'/api/accounts/{self.person.pk}/').data['tutor_profile']
        self.assertNotIn('review_note', public)

    def test_rejecting_a_tutor_who_was_in_tutor_role_returns_them_to_learner(self):
        self.activate_profile()
        self.review('approve', self.person)
        Account.objects.filter(pk=self.person.pk).update(active_role='TUTOR')
        self.review('reject', self.person, 'Se detectó información falsa.')
        self.assertEqual(Account.objects.get(pk=self.person.pk).active_role, 'LEARNER')

    def test_fixing_and_resending_a_rejected_profile_sends_it_back_to_review(self):
        self.activate_profile()
        self.review('reject', self.person, 'Falta información sobre tu experiencia.')
        r = self.activate_profile(bio='Monitor de cálculo durante tres semestres.')
        profile = r.data['tutor_profile']
        self.assertEqual((profile['approval_status'], profile['review_note']), ('PENDING', ''))

    def test_editing_an_approved_profile_keeps_it_approved(self):
        self.activate_profile()
        self.review('approve', self.person)
        r = self.activate_profile(bio='Nueva presentación.')
        self.assertEqual(r.data['tutor_profile']['approval_status'], 'APPROVED')

    def test_deactivating_does_not_resubmit_a_rejected_profile(self):
        self.activate_profile()
        self.review('reject', self.person, 'Falta información sobre tu experiencia.')
        self.as_user(self.person)
        self.client.put('/api/accounts/me/tutor-profile/', {
            'bio': '', 'active': False, 'subject_ids': [], 'availability': []}, format='json')
        self.assertEqual(TutorProfile.objects.get().approval_status, 'REJECTED')

    def test_unknown_tutor_gets_404(self):
        r = self.review('approve', self.admin)
        self.assertEqual(r.status_code, 404)

    def test_approving_clears_a_previous_rejection_note(self):
        self.activate_profile()
        self.review('reject', self.person, 'Falta información sobre tu experiencia.')
        self.review('approve', self.person)
        profile = TutorProfile.objects.get()
        self.assertEqual((profile.approval_status, profile.review_note), ('APPROVED', ''))


class ReviewListTests(TutorApprovalBase):
    def test_lists_only_active_pending_profiles_by_default(self):
        self.activate_profile()
        other = testing.account('otra@unal.edu.co')
        TutorProfile.objects.create(account=other, active=False)  # nunca lo envió a revisión
        testing.tutor('aprobado@unal.edu.co')
        self.client.force_authenticate(self.admin)
        rows = self.client.get('/api/admin/tutors/').data
        self.assertEqual([r['id'] for r in rows], [str(self.person.pk)])
        row = rows[0]
        self.assertEqual(row['institutional_email'], 'nuevo@unal.edu.co')
        self.assertEqual(row['subjects'], [self.subject.name])
        self.assertEqual(row['approval_status'], 'PENDING')

    def test_status_filter_and_validation(self):
        testing.tutor('aprobado@unal.edu.co')
        self.client.force_authenticate(self.admin)
        self.assertEqual(len(self.client.get('/api/admin/tutors/', {'status': 'APPROVED'}).data), 1)
        self.assertEqual(self.client.get('/api/admin/tutors/', {'status': 'NOPE'}).status_code, 400)

    def test_decision_response_shows_who_reviewed(self):
        self.activate_profile()
        r = self.review('approve', self.person)
        self.assertEqual((r.data['approval_status'], r.data['reviewed_by']), ('APPROVED', 'Administración'))
        self.assertIsNotNone(r.data['reviewed_at'])

    def test_non_admin_cannot_decide(self):
        self.activate_profile()
        self.client.force_authenticate(testing.account('otro@unal.edu.co'))
        r = self.client.post(f'/api/admin/tutors/{self.person.pk}/approve/', {}, format='json')
        self.assertEqual(r.status_code, 403)
        self.assertEqual(TutorProfile.objects.get().approval_status, 'PENDING')

    def test_decision_invalidates_the_cached_tutor_list(self):
        approved = testing.tutor('aprobado@unal.edu.co')
        self.activate_profile()
        self.client.force_authenticate(None)
        self.assertEqual(len(self.client.get('/api/tutors/').data), 1)  # llena la caché
        self.review('approve', self.person)
        self.client.force_authenticate(None)
        self.assertEqual(len(self.client.get('/api/tutors/').data), 2)
        self.assertTrue(approved.is_active_tutor)


class AuditLogTests(TutorApprovalBase):
    def test_decisions_are_recorded_with_who_what_when_and_on_whom(self):
        self.activate_profile()
        self.review('reject', self.person, 'Falta información sobre tu experiencia.')
        self.activate_profile()
        self.review('approve', self.person)
        rows = AdminAuditLog.objects.order_by('id')
        self.assertEqual([r.action for r in rows], ['TUTOR_REJECTED', 'TUTOR_APPROVED'])
        first = rows[0]
        self.assertEqual(first.actor, self.admin)
        self.assertIn('Administración', first.actor_label)
        self.assertEqual((first.target_type, first.target_id), ('account', str(self.person.pk)))
        self.assertIn('nuevo@unal.edu.co', first.target_label)
        self.assertEqual(first.detail, 'Falta información sobre tu experiencia.')
        self.assertIsNotNone(first.created_at)

    def test_audit_api_lists_newest_first_with_readable_labels(self):
        self.activate_profile()
        self.review('approve', self.person)
        self.client.force_authenticate(self.admin)
        data = self.client.get('/api/admin/audit/').data
        self.assertEqual(data['count'], 1)
        row = data['results'][0]
        self.assertEqual(row['action_label'], 'Aprobó un tutor')
        self.assertEqual(row['actor_id'], str(self.admin.pk))
        self.assertEqual(row['target_id'], str(self.person.pk))

    def test_audit_api_filters_by_action_and_paginates(self):
        self.activate_profile()
        self.review('reject', self.person, 'Falta información sobre tu experiencia.')
        for _ in range(55):
            AdminAuditLog.objects.create(actor=self.admin, actor_label='x', action='TUTOR_APPROVED')
        self.client.force_authenticate(self.admin)
        page1 = self.client.get('/api/admin/audit/').data
        self.assertEqual((page1['count'], len(page1['results'])), (56, 50))
        page2 = self.client.get('/api/admin/audit/', {'page': 2}).data
        self.assertEqual(len(page2['results']), 6)
        rejected = self.client.get('/api/admin/audit/', {'action': 'TUTOR_REJECTED'}).data
        self.assertEqual(rejected['count'], 1)
        self.assertEqual(self.client.get('/api/admin/audit/', {'page': 'x'}).status_code, 400)

    def test_audit_log_survives_deleting_the_actor(self):
        self.activate_profile()
        self.review('approve', self.person)
        Account.objects.filter(pk=self.admin.pk).delete()
        entry = AdminAuditLog.objects.get()
        self.assertIsNone(entry.actor)
        self.assertIn('admin', entry.actor_label)

    def test_django_admin_does_not_allow_editing_or_deleting_the_log(self):
        from django.contrib import admin
        model_admin = admin.site._registry[AdminAuditLog]
        request = type('R', (), {'user': self.admin})()
        self.assertFalse(model_admin.has_add_permission(request))
        self.assertFalse(model_admin.has_change_permission(request))
        self.assertFalse(model_admin.has_delete_permission(request))


class OtherApprovalRulesTests(TutorApprovalBase):
    def test_pending_tutor_cannot_apply_to_an_open_request(self):
        from tutoring import services as tutoring_services
        learner = testing.account('aprendiz@unal.edu.co')
        start = testing.in_days(4)
        request = tutoring_services.create_post(learner, {
            'type': 'REQUEST', 'subject': self.subject, 'title': 'Necesito ayuda', 'description': '',
            'modality': 'VIRTUAL', 'place': '', 'price': 15000, 'capacity': 1,
            'starts_at': start, 'ends_at': start + timedelta(hours=1)})
        self.activate_profile()
        self.as_user(self.person)
        message = 'Puedo ayudarte porque di monitoría de este curso.'
        r = self.client.post(f'/api/posts/{request.pk}/responses/', {'message': message}, format='json')
        self.assertEqual((r.status_code, r.data['code']), (400, 'NOT_TUTOR'))
        self.review('approve', self.person)
        self.as_user(self.person)
        self.assertEqual(self.client.post(f'/api/posts/{request.pk}/responses/', {'message': message}, format='json').status_code, 201)

    def test_pending_tutor_cannot_receive_direct_requests(self):
        self.activate_profile()
        self.as_user(testing.account('aprendiz@unal.edu.co'))
        start = testing.in_days(4)
        r = self.client.post(f'/api/tutors/{self.person.pk}/requests/', {
            'subject_id': self.subject.pk, 'title': 'Ayuda', 'modality': 'VIRTUAL', 'price': 15000,
            'starts_at': start.isoformat(), 'ends_at': (start + timedelta(hours=1)).isoformat()}, format='json')
        self.assertEqual((r.status_code, r.data['code']), (400, 'NOT_TUTOR'))

    def test_existing_profiles_are_approved_by_the_data_migration(self):
        from importlib import import_module
        from django.apps import apps
        migration = import_module('accounts.migrations.0005_approve_existing_tutors')
        old = testing.account('viejo@unal.edu.co')
        TutorProfile.objects.create(account=old, active=True)  # nace PENDING con el modelo actual
        rejected = testing.account('rechazado@unal.edu.co')
        TutorProfile.objects.create(account=rejected, active=True, approval_status='REJECTED')
        migration.approve_existing(apps, None)
        self.assertEqual(TutorProfile.objects.get(account=old).approval_status, 'APPROVED')
        self.assertEqual(TutorProfile.objects.get(account=rejected).approval_status, 'REJECTED')

    def test_demo_seed_tutors_and_camilo_are_approved(self):
        from tutoring import synthetic
        testing.account(synthetic.CAMILO_EMAIL, 'Camilo', is_admin=True, is_local_admin=True)
        synthetic.enable()
        self.assertFalse(TutorProfile.objects.exclude(approval_status='APPROVED').exists())
        self.assertTrue(TutorProfile.objects.filter(account__email=synthetic.CAMILO_EMAIL).exists())


class DjangoAdminReviewTests(TutorApprovalBase):
    """Revisar desde el sitio /admin de Django también deja registro."""

    def setUp(self):
        super().setUp()
        self.activate_profile()
        self.profile = TutorProfile.objects.get()
        self.client.force_login(self.admin)

    def form_data(self, **changes):
        data = {'account': self.person.pk, 'bio': self.profile.bio, 'active': 'on', 'subjects': [self.subject.pk],
                'approval_status': 'APPROVED', 'review_note': '',
                'availability-TOTAL_FORMS': 0, 'availability-INITIAL_FORMS': 0,
                'availability-MIN_NUM_FORMS': 0, 'availability-MAX_NUM_FORMS': 1000}
        data.update(changes)
        return data

    def test_approving_from_django_admin_records_reviewer_and_audit(self):
        r = self.client.post(f'/admin/accounts/tutorprofile/{self.profile.pk}/change/', self.form_data())
        self.assertEqual(r.status_code, 302)
        self.profile.refresh_from_db()
        self.assertEqual((self.profile.approval_status, self.profile.reviewed_by), ('APPROVED', self.admin))
        self.assertTrue(AdminAuditLog.objects.filter(action='TUTOR_APPROVED', target_id=str(self.person.pk)).exists())

    def test_rejecting_from_django_admin_needs_a_reason(self):
        r = self.client.post(f'/admin/accounts/tutorprofile/{self.profile.pk}/change/',
                             self.form_data(approval_status='REJECTED'))
        self.assertEqual(r.status_code, 200)  # el formulario vuelve con el error
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.approval_status, 'PENDING')
        r = self.client.post(f'/admin/accounts/tutorprofile/{self.profile.pk}/change/',
                             self.form_data(approval_status='REJECTED', review_note='Falta experiencia comprobable.'))
        self.assertEqual(r.status_code, 302)
        self.assertTrue(AdminAuditLog.objects.filter(action='TUTOR_REJECTED').exists())

    def test_editing_without_changing_the_status_does_not_log(self):
        self.client.post(f'/admin/accounts/tutorprofile/{self.profile.pk}/change/',
                         self.form_data(approval_status='PENDING', bio='Otra presentación.'))
        self.assertFalse(AdminAuditLog.objects.exists())
