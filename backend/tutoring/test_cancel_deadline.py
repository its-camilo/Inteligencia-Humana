"""Plazo de 15 minutos para cancelar tutorías o entregar cupos."""
from datetime import timedelta

from django.utils import timezone
from rest_framework.test import APITestCase

from catalog.models import Category, Subject
from tutoring import scheduling, services
from tutoring.models import Post, TutoringSession
from tutoring.tests import make_account


class CancelDeadlineTests(APITestCase):
    def setUp(self):
        self.subject = Subject.objects.create(category=Category.objects.create(name='Académico'), name='Cálculo')
        self.tutor = make_account('beto', tutor_of=[self.subject])
        self.learner = make_account('ana')
        self.start = timezone.now() + timedelta(minutes=45)

    def as_user(self, account):
        self.client.force_authenticate(account)
        return self.client

    def _offer(self, capacity=2):
        body = {
            'type': 'OFFER', 'subject_id': self.subject.pk, 'title': 'Clase',
            'modality': 'VIRTUAL', 'price': 15000, 'capacity': capacity,
            'starts_at': self.start.isoformat(),
            'ends_at': (self.start + timedelta(hours=1)).isoformat(),
        }
        r = self.as_user(self.tutor).post('/api/posts/', body, format='json')
        self.assertEqual(r.status_code, 201)
        Post.objects.filter(pk=r.data['id']).update(price=0)
        return Post.objects.get(pk=r.data['id'])

    def test_cancel_session_rejects_inside_15_minutes(self):
        post = self._offer(capacity=1)
        self.as_user(self.learner).post(f'/api/posts/{post.pk}/responses/', {'message': ''}, format='json')
        session = TutoringSession.objects.get(post=post)
        Post.objects.filter(pk=post.pk).update(starts_at=timezone.now() + timedelta(minutes=10))
        r = self.as_user(self.learner).post(f'/api/sessions/{session.pk}/cancel/')
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.data['code'], 'CANCEL_CLOSED')

    def test_leave_offer_rejects_inside_15_minutes(self):
        post = self._offer()
        self.as_user(self.learner).post(f'/api/posts/{post.pk}/responses/', {'message': ''}, format='json')
        Post.objects.filter(pk=post.pk).update(starts_at=timezone.now() + timedelta(minutes=10))
        with self.assertRaises(services.DomainError) as ctx:
            scheduling.leave_offer(self.learner, post.pk)
        self.assertEqual(ctx.exception.code, 'CANCEL_CLOSED')

    def test_cancel_post_rejects_inside_15_minutes(self):
        post = self._offer()
        Post.objects.filter(pk=post.pk).update(starts_at=timezone.now() + timedelta(minutes=10))
        r = self.as_user(self.tutor).post(f'/api/posts/{post.pk}/cancel/')
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.data['code'], 'CANCEL_CLOSED')