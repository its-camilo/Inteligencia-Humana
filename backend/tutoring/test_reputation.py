"""Reputación real: tutorías realizadas como tutor (sin calificaciones inventadas).

Corre con: python manage.py test tutoring
"""
from datetime import timedelta

from django.core.cache import cache
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APITestCase

from accounts.availability import slot_for
from accounts.models import Account, TutorProfile
from catalog.models import Category, Subject
from tutoring.models import Post, PostResponse, SessionParticipant, TutoringSession


def account(user, **extra):
    email = f'{user}@unal.edu.co'
    return Account.objects.create(username=email, email=email, full_name=user.title(), **extra)


def tutor_account(user, subject):
    a = account(user)
    profile = TutorProfile.objects.create(approval_status='APPROVED', account=a, bio='Tutor de prueba con bio suficiente.', active=True)
    profile.subjects.set([subject])
    start = (timezone.now() + timedelta(days=5)).replace(hour=10, minute=0, second=0, microsecond=0)
    slot_for(profile, start, start + timedelta(hours=3)).save()
    return a


def record_session(tutor, learner, subject, status, role=SessionParticipant.Role.TUTOR):
    """Una tutoría con `tutor` y `learner` en el rol indicado para `tutor`."""
    start = timezone.now() - timedelta(days=10)
    post = Post.objects.create(author=tutor, type=Post.Type.OFFER, subject=subject, title='Sesión de prueba',
                               modality=Post.Modality.VIRTUAL, price=10000, capacity=2,
                               starts_at=start, ends_at=start + timedelta(hours=1))
    session = TutoringSession.objects.create(post=post, status=status)
    SessionParticipant.objects.create(session=session, account=tutor, role=role)
    other = SessionParticipant.Role.LEARNER if role == SessionParticipant.Role.TUTOR else SessionParticipant.Role.TUTOR
    SessionParticipant.objects.create(session=session, account=learner, role=other)
    return session


class TutoringCountRuleTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.subject = Subject.objects.create(category=Category.objects.create(name='Académico'), name='Física')
        self.tutor = tutor_account('tutor', self.subject)
        self.learner = account('aprendiz')

    def me_count(self):
        self.client.force_authenticate(self.tutor)
        value = self.client.get('/api/accounts/me/').data['completed_tutorings']
        self.client.force_authenticate(None)
        return value

    def test_counts_only_completed_sessions_where_the_account_taught(self):
        record_session(self.tutor, self.learner, self.subject, TutoringSession.Status.COMPLETED)
        record_session(self.tutor, self.learner, self.subject, TutoringSession.Status.COMPLETED)
        record_session(self.tutor, self.learner, self.subject, TutoringSession.Status.SCHEDULED)
        record_session(self.tutor, self.learner, self.subject, TutoringSession.Status.CANCELLED)
        record_session(self.tutor, self.learner, self.subject, TutoringSession.Status.COMPLETED,
                       role=SessionParticipant.Role.LEARNER)  # la misma persona como aprendiz: no cuenta
        self.assertEqual(self.me_count(), 2)

    def test_learner_with_no_sessions_as_tutor_has_zero(self):
        record_session(self.tutor, self.learner, self.subject, TutoringSession.Status.COMPLETED)
        self.client.force_authenticate(self.learner)
        self.assertEqual(self.client.get('/api/accounts/me/').data['completed_tutorings'], 0)

    def test_count_shows_in_public_profile_and_directory(self):
        record_session(self.tutor, self.learner, self.subject, TutoringSession.Status.COMPLETED)
        public = self.client.get(f'/api/accounts/{self.tutor.pk}/').data
        self.assertEqual(public['completed_tutorings'], 1)
        directory = self.client.get('/api/tutors/').data
        self.assertEqual(directory[0]['completed_tutorings'], 1)

    def test_count_shows_in_responses_of_a_request(self):
        request = Post.objects.create(
            author=self.learner, type=Post.Type.REQUEST, subject=self.subject, title='Ayuda con vectores',
            modality=Post.Modality.VIRTUAL, price=20000, capacity=1,
            starts_at=timezone.now() + timedelta(days=4), ends_at=timezone.now() + timedelta(days=4, hours=1))
        PostResponse.objects.create(post=request, responder=self.tutor, message='Puedo ayudarte con vectores.')
        record_session(self.tutor, self.learner, self.subject, TutoringSession.Status.COMPLETED)
        self.client.force_authenticate(self.learner)
        data = self.client.get(f'/api/posts/{request.pk}/responses/').data
        self.assertEqual(data[0]['responder']['completed_tutorings'], 1)

    def test_no_stars_or_average_fields(self):
        data = self.client.get(f'/api/accounts/{self.tutor.pk}/').data
        for key in data:
            self.assertNotIn(key, {'rating', 'average', 'stars', 'reviews', 'rating_average'})


class TutoringCountQueryBudgetTests(APITestCase):
    """Las consultas no crecen con el número de tutores ni de postulantes (sin N+1)."""

    def setUp(self):
        cache.clear()
        self.subject = Subject.objects.create(category=Category.objects.create(name='Académico'), name='Química')
        self.learner = account('aprendiz')

    def count_queries(self, url, as_user=None):
        cache.clear()
        if as_user:
            self.client.force_authenticate(as_user)
        with CaptureQueriesContext(connection) as ctx:
            r = self.client.get(url)
        self.client.force_authenticate(None)
        self.assertEqual(r.status_code, 200, url)
        return len(ctx.captured_queries)

    def add_tutor_with_sessions(self, i):
        tutor = tutor_account(f'extra{i}', self.subject)
        for _ in range(i + 1):
            record_session(tutor, self.learner, self.subject, TutoringSession.Status.COMPLETED)
        return tutor

    def test_directory_query_count_does_not_grow_with_tutors(self):
        self.add_tutor_with_sessions(0)  # con filas: Django omite los prefetch si la lista está vacía
        before = self.count_queries('/api/tutors/')
        for i in range(1, 6):
            self.add_tutor_with_sessions(i)
        self.assertEqual(before, self.count_queries('/api/tutors/'))

    def test_responses_query_count_does_not_grow_with_responders(self):
        request = Post.objects.create(
            author=self.learner, type=Post.Type.REQUEST, subject=self.subject, title='Pedido de laboratorio',
            modality=Post.Modality.VIRTUAL, price=20000, capacity=1,
            starts_at=timezone.now() + timedelta(days=4), ends_at=timezone.now() + timedelta(days=4, hours=1))
        url = f'/api/posts/{request.pk}/responses/'
        PostResponse.objects.create(post=request, responder=self.add_tutor_with_sessions(0), message='Primera postulación.')
        before = self.count_queries(url, as_user=self.learner)
        for i in range(1, 6):
            PostResponse.objects.create(post=request, responder=self.add_tutor_with_sessions(i),
                                        message=f'Postulación número {i}.')
        self.assertEqual(before, self.count_queries(url, as_user=self.learner))

    def test_my_responses_query_count_does_not_grow(self):
        tutor = tutor_account('propio', self.subject)
        mine_url = '/api/responses/mine/'
        requests = []
        for i in range(2):
            req = Post.objects.create(
                author=account(f'pide{i}'), type=Post.Type.REQUEST, subject=self.subject, title=f'Pedido {i}',
                modality=Post.Modality.VIRTUAL, price=20000, capacity=1,
                starts_at=timezone.now() + timedelta(days=4), ends_at=timezone.now() + timedelta(days=4, hours=1))
            PostResponse.objects.create(post=req, responder=tutor, message='Puedo ayudarte con esto.')
            requests.append(req)
        before = self.count_queries(mine_url, as_user=tutor)
        for i in range(2, 6):
            req = Post.objects.create(
                author=account(f'pide{i}'), type=Post.Type.REQUEST, subject=self.subject, title=f'Pedido {i}',
                modality=Post.Modality.VIRTUAL, price=20000, capacity=1,
                starts_at=timezone.now() + timedelta(days=4), ends_at=timezone.now() + timedelta(days=4, hours=1))
            PostResponse.objects.create(post=req, responder=tutor, message='Puedo ayudarte con esto.')
        self.assertEqual(before, self.count_queries(mine_url, as_user=tutor))
