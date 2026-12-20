"""Administración de materias (HU-19): crear, editar y borrar solo si no tienen uso.

Corre con: DB_ENGINE=sqlite python manage.py test catalog.test_admin_subjects
"""
from datetime import timedelta

from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APITestCase

from accounts import services
from accounts.models import Account, AdminAuditLog
from catalog.models import Category, Subject
from config import testing
from tutoring import services as tutoring_services
from tutoring.models import Post

PASSWORD = 'una-clave-larga-y-unica-1'


class SubjectAdminBase(APITestCase):
    def setUp(self):
        cache.clear()
        self.admin, _ = services.create_local_admin('admin', PASSWORD)
        self.category = Category.objects.create(name='Académico')
        self.calculo = Subject.objects.create(category=self.category, name='Cálculo')
        self.learner = testing.account('ana@unal.edu.co', 'Ana')

    def as_admin(self):
        self.client.force_authenticate(Account.objects.get(pk=self.admin.pk))


class SubjectAdminAccessTests(SubjectAdminBase):
    def test_anonymous_gets_401_everywhere(self):
        self.assertEqual(self.client.get('/api/admin/subjects/').status_code, 401)
        self.assertEqual(self.client.post('/api/admin/subjects/', {}, format='json').status_code, 401)
        self.assertEqual(self.client.put(f'/api/admin/subjects/{self.calculo.pk}/', {}, format='json').status_code, 401)
        self.assertEqual(self.client.delete(f'/api/admin/subjects/{self.calculo.pk}/').status_code, 401)

    def test_learner_gets_403_and_the_catalog_is_untouched(self):
        self.client.force_authenticate(self.learner)
        self.assertEqual(self.client.get('/api/admin/subjects/').status_code, 403)
        self.assertEqual(self.client.post('/api/admin/subjects/', {'name': 'Física', 'category_id': self.category.pk},
                                          format='json').status_code, 403)
        self.assertEqual(self.client.delete(f'/api/admin/subjects/{self.calculo.pk}/').status_code, 403)
        self.assertTrue(Subject.objects.filter(pk=self.calculo.pk).exists())


class SubjectAdminCreateTests(SubjectAdminBase):
    def test_creates_the_subject_audits_it_and_shows_it_in_the_public_catalog(self):
        self.as_admin()
        r = self.client.post('/api/admin/subjects/', {'name': '  Física I ', 'category_id': self.category.pk},
                             format='json')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data['name'], 'Física I')
        self.assertEqual(r.data['category_name'], 'Académico')
        self.assertEqual((r.data['posts'], r.data['tutors']), (0, 0))
        self.assertTrue(AdminAuditLog.objects.filter(action=AdminAuditLog.Action.SUBJECT_CREATED,
                                                     target_label='Física I (Académico)').exists())
        names = [s['name'] for s in self.client.get('/api/subjects/').data]
        self.assertIn('Física I', names)

    def test_duplicate_name_ignores_case_and_is_a_409(self):
        self.as_admin()
        r = self.client.post('/api/admin/subjects/', {'name': 'CÁLCULO', 'category_id': self.category.pk}, format='json')
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.data['code'], 'DUPLICATE')

    def test_blank_name_and_unknown_category_are_refused(self):
        self.as_admin()
        self.assertEqual(self.client.post('/api/admin/subjects/', {'name': '   ', 'category_id': self.category.pk},
                                          format='json').status_code, 400)
        self.assertEqual(self.client.post('/api/admin/subjects/', {'name': 'Química', 'category_id': 999999},
                                          format='json').status_code, 404)

    def test_list_shows_usage_counts(self):
        self.as_admin()
        rows = {s['name']: s for s in self.client.get('/api/admin/subjects/').data}
        self.assertEqual(rows['Cálculo']['category_name'], 'Académico')
        self.assertEqual((rows['Cálculo']['posts'], rows['Cálculo']['tutors']), (0, 0))


class SubjectAdminEditTests(SubjectAdminBase):
    def test_renames_and_records_the_previous_name(self):
        self.as_admin()
        r = self.client.put(f'/api/admin/subjects/{self.calculo.pk}/',
                            {'name': 'Cálculo diferencial', 'category_id': self.category.pk}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data['name'], 'Cálculo diferencial')
        entry = AdminAuditLog.objects.get(action=AdminAuditLog.Action.SUBJECT_UPDATED)
        self.assertEqual(entry.detail, 'Antes: Cálculo (Académico)')
        self.assertEqual(entry.target_id, str(self.calculo.pk))

    def test_keeping_the_same_name_is_allowed(self):
        self.as_admin()
        r = self.client.put(f'/api/admin/subjects/{self.calculo.pk}/',
                            {'name': 'cálculo', 'category_id': self.category.pk}, format='json')
        self.assertEqual(r.status_code, 200, r.data)

    def test_renaming_onto_another_subject_is_a_409(self):
        Subject.objects.create(category=self.category, name='Física')
        self.as_admin()
        r = self.client.put(f'/api/admin/subjects/{self.calculo.pk}/',
                            {'name': 'Física', 'category_id': self.category.pk}, format='json')
        self.assertEqual(r.status_code, 409)
        self.assertEqual(Subject.objects.get(pk=self.calculo.pk).name, 'Cálculo')

    def test_rename_is_visible_in_the_tutor_search(self):
        tutor = testing.tutor('tutora@unal.edu.co', subjects=[self.calculo], name='Tutora Cálculo')
        self.as_admin()
        self.client.put(f'/api/admin/subjects/{self.calculo.pk}/',
                        {'name': 'Cálculo II', 'category_id': self.category.pk}, format='json')
        self.client.force_authenticate(None)
        names = [t['full_name'] for t in self.client.get('/api/tutors/', {'text': 'Cálculo II'}).data]
        self.assertIn(tutor.full_name, names)


class SubjectAdminDeleteTests(SubjectAdminBase):
    def test_deletes_an_unused_subject_and_audits_it(self):
        spare = Subject.objects.create(category=self.category, name='Química')
        self.as_admin()
        self.assertEqual(self.client.delete(f'/api/admin/subjects/{spare.pk}/').status_code, 204)
        self.assertFalse(Subject.objects.filter(pk=spare.pk).exists())
        self.assertTrue(AdminAuditLog.objects.filter(action=AdminAuditLog.Action.SUBJECT_DELETED,
                                                     target_label='Química (Académico)').exists())

    def test_refuses_to_delete_a_subject_that_tutors_teach(self):
        testing.tutor('tutora@unal.edu.co', subjects=[self.calculo])
        self.as_admin()
        r = self.client.delete(f'/api/admin/subjects/{self.calculo.pk}/')
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.data['code'], 'IN_USE')
        self.assertIn('1 tutores', r.data['detail'])
        self.assertTrue(Subject.objects.filter(pk=self.calculo.pk).exists())

    def test_refuses_to_delete_a_subject_with_posts(self):
        start = timezone.now() + timedelta(days=2)
        tutoring_services.create_post(self.learner, {
            'type': Post.Type.REQUEST, 'subject': self.calculo, 'title': 'Límites', 'description': '',
            'modality': Post.Modality.VIRTUAL, 'place': '', 'price': 0, 'capacity': 1, 'starts_at': start,
            'ends_at': start + timedelta(hours=1)})
        self.as_admin()
        r = self.client.delete(f'/api/admin/subjects/{self.calculo.pk}/')
        self.assertEqual(r.status_code, 409)
        self.assertIn('1 publicaciones', r.data['detail'])
        rows = {s['name']: s for s in self.client.get('/api/admin/subjects/').data}
        self.assertEqual(rows['Cálculo']['posts'], 1)

    def test_unknown_subject_is_404(self):
        self.as_admin()
        self.assertEqual(self.client.delete('/api/admin/subjects/999999/').status_code, 404)
