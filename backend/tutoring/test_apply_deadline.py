"""Plazo de 30 minutos para postularse o tomar cupo."""
from datetime import timedelta

from django.utils import timezone
from rest_framework.test import APITestCase

from accounts.availability import slot_for
from accounts.models import TutorProfile
from catalog.models import Category, Subject

from .models import Post
from .tests import make_account


class ApplyDeadlineTests(APITestCase):
    def setUp(self):
        self.subject = Subject.objects.create(category=Category.objects.create(name='Académico'), name='Cálculo')
        self.learner = make_account('ana')
        self.tutor = make_account('beto', tutor_of=[self.subject])
        self.start = timezone.now() + timedelta(minutes=45)

    def _offer(self):
        body = {
            'type': 'OFFER', 'subject_id': self.subject.pk, 'title': 'Clase corta',
            'modality': 'VIRTUAL', 'price': 15000, 'capacity': 2,
            'starts_at': self.start.isoformat(),
            'ends_at': (self.start + timedelta(hours=1)).isoformat(),
        }
        r = self.as_user(self.tutor).post('/api/posts/', body, format='json')
        self.assertEqual(r.status_code, 201)
        Post.objects.filter(pk=r.data['id']).update(price=0)
        return r.data['id']

    def as_user(self, account):
        self.client.force_authenticate(account)
        return self.client

    def test_respond_rejects_inside_30_minutes(self):
        post_id = self._offer()
        Post.objects.filter(pk=post_id).update(starts_at=timezone.now() + timedelta(minutes=20))
        r = self.as_user(self.learner).post(
            f'/api/posts/{post_id}/responses/', {'message': ''}, format='json')
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.data['code'], 'APPLY_CLOSED')

    def test_confirm_paid_seat_after_apply_cutoff_returns_none(self):
        from tutoring import services

        post_id = self._offer()
        Post.objects.filter(pk=post_id).update(
            starts_at=timezone.now() + timedelta(minutes=10),
            price=2000,
        )
        result = services.confirm_paid_seat(post_id, self.learner.pk)
        self.assertIsNone(result)