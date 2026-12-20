"""Perfil demo de Valeria Rojas Peña (demo.vrojas) cargado por seed_demo.

Corre con: python manage.py test tutoring
"""
from datetime import datetime

from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APITestCase

from accounts.availability import covers_any
from accounts.models import Account
from tutoring import synthetic
from tutoring.models import Post, PostResponse, SessionParticipant, TutoringSession

VALERIA_EMAIL = 'demo.vrojas@unal.edu.co'


class ValeriaDemoProfileTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        # Con la cuenta real de Camilo presente, el seed también cruza su historial con el de Valeria.
        Account.objects.create(username=synthetic.CAMILO_EMAIL, email=synthetic.CAMILO_EMAIL,
                               full_name='Camilo', is_admin=True, is_local_admin=True)
        synthetic.enable()
        cls.valeria = Account.objects.get(email=VALERIA_EMAIL)

    def setUp(self):
        cache.clear()
        self.client.force_authenticate(self.valeria)

    def sessions(self):
        return self.client.get('/api/sessions/mine/').data

    def test_profile_is_an_active_tutor_with_complete_data(self):
        me = self.client.get('/api/accounts/me/').data
        profile = me['tutor_profile']
        self.assertTrue(profile['active'])
        self.assertGreater(len(profile['bio']), 150)
        self.assertEqual(me['faculty'], 'Ingeniería')
        subjects = set(Account.objects.get(pk=self.valeria.pk).tutor_profile.subjects.values_list('name', flat=True))
        self.assertEqual(subjects, {'Programación', 'Álgebra lineal', 'Cálculo diferencial'})
        self.assertEqual(set(self.valeria.interest_categories.values_list('name', flat=True)),
                         {'Académico', 'Deportivo'})
        days = {s['weekday'] for s in profile['availability']}
        self.assertGreaterEqual(len(days), 3)

    def test_four_completed_sessions_as_tutor_with_demo_learners(self):
        as_tutor = [s for s in self.sessions() if s['status'] == 'COMPLETED' and s['my_role'] == 'TUTOR']
        self.assertEqual(len(as_tutor), 4)
        for session in as_tutor:
            self.assertEqual(session['post']['author_id'], str(self.valeria.pk))
            self.assertEqual(session['post']['status'], 'FULL')
            self.assertTrue(session['counterparts'])
            for learner in session['counterparts']:
                self.assertTrue(learner['institutional_email'].startswith('demo.'))

    def test_one_completed_session_as_learner_with_camilo_as_tutor(self):
        as_learner = [s for s in self.sessions() if s['status'] == 'COMPLETED' and s['my_role'] == 'LEARNER']
        self.assertEqual(len(as_learner), 1)
        camilo = Account.objects.get(email=synthetic.CAMILO_EMAIL)
        self.assertEqual(as_learner[0]['post']['author_id'], str(camilo.pk))

    def test_completed_roles_in_database(self):
        completed = TutoringSession.objects.filter(status=TutoringSession.Status.COMPLETED,
                                                   participants__account=self.valeria)
        roles = [SessionParticipant.objects.get(session=s, account=self.valeria).role for s in completed]
        self.assertEqual(roles.count(SessionParticipant.Role.TUTOR), 4)
        self.assertEqual(roles.count(SessionParticipant.Role.LEARNER), 1)

    def test_two_scheduled_future_sessions_as_tutor(self):
        scheduled = [s for s in self.sessions() if s['status'] == 'SCHEDULED' and s['my_role'] == 'TUTOR']
        self.assertEqual(len(scheduled), 2)
        for session in scheduled:
            self.assertGreater(datetime.fromisoformat(session['post']['starts_at']), timezone.now())

    def test_two_scheduled_sessions_as_learner_with_demo_tutors(self):
        learning = [s for s in self.sessions() if s['status'] == 'SCHEDULED' and s['my_role'] == 'LEARNER']
        self.assertEqual(len(learning), 2)
        for session in learning:
            self.assertTrue(session['counterparts'])
            for tutor in session['counterparts']:
                self.assertTrue(tutor['institutional_email'].startswith('demo.'))

    def test_pending_application_by_valeria_on_a_demo_request(self):
        pending = PostResponse.objects.filter(responder=self.valeria, status=PostResponse.Status.PENDING,
                                              post__type=Post.Type.REQUEST, post__author__email__startswith='demo.')
        self.assertTrue(pending.exists())

    def test_pending_applications_received_on_her_open_request(self):
        received = PostResponse.objects.filter(post__author=self.valeria, post__type=Post.Type.REQUEST,
                                               post__status=Post.Status.OPEN, status=PostResponse.Status.PENDING)
        self.assertEqual(received.count(), 2)  # Julián y Camilo

    def test_direct_requests_received_one_pending_one_accepted(self):
        profile = self.valeria.tutor_profile
        self.assertTrue(Post.objects.filter(target_tutor=self.valeria, status=Post.Status.FULL).exists())
        pending = Post.objects.filter(target_tutor=self.valeria, status=Post.Status.OPEN)
        self.assertEqual(pending.count(), 1)
        post = pending.get()
        self.assertTrue(profile.subjects.filter(pk=post.subject_id).exists())
        self.assertTrue(covers_any(profile.availability.all(), post.starts_at, post.ends_at))

    def test_open_future_offer_is_on_the_board_with_a_partial_seat_taken(self):
        # Valeria tiene además las ofertas gratuitas de prueba de Calendar: se filtra por título.
        title = 'Programación para principiantes: primer programa en Python'
        offers = self.client.get('/api/posts/', {'type': 'OFFER'}).data
        mine = [p for p in offers if p['author_id'] == str(self.valeria.pk) and p['title'] == title]
        self.assertEqual(len(mine), 1)
        self.assertEqual(mine[0]['status'], Post.Status.OPEN)
        self.assertEqual(mine[0]['response_count'], 1)
        post = Post.objects.get(author=self.valeria, title=title)
        self.assertLess(post.responses.filter(status=PostResponse.Status.ACCEPTED).count(), post.capacity)

    def test_valeria_appears_in_tutor_search(self):
        self.client.force_authenticate(None)
        ids = [t['id'] for t in self.client.get('/api/tutors/', {'text': 'programacion'}).data]
        self.assertIn(str(self.valeria.pk), ids)
        ids = [t['id'] for t in self.client.get('/api/tutors/', {'text': 'Calculo diferencial'}).data]
        self.assertIn(str(self.valeria.pk), ids)

    def test_disabling_removes_valeria_and_keeps_real_accounts(self):
        real = Account.objects.create(username='real@unal.edu.co', email='real@unal.edu.co', full_name='Real')
        self.client.force_authenticate(None)
        synthetic.disable()
        self.assertFalse(Account.objects.filter(email=VALERIA_EMAIL).exists())
        self.assertTrue(Account.objects.filter(pk=real.pk).exists())
        self.assertFalse(Post.objects.filter(author__email__startswith='demo.').exists())

    def test_enabling_again_is_idempotent_for_valeria(self):
        def snapshot():
            return {
                'accounts': Account.objects.filter(email=VALERIA_EMAIL).count(),
                'posts': Post.objects.filter(author__email=VALERIA_EMAIL).count(),
                'responses': PostResponse.objects.filter(responder__email=VALERIA_EMAIL).count(),
                'sessions': TutoringSession.objects.filter(participants__account__email=VALERIA_EMAIL).count(),
            }
        first = snapshot()
        synthetic.enable()
        self.assertEqual(snapshot(), first)
        self.assertEqual(first['accounts'], 1)
