"""Consultas por petición: las listas no deben crecer en consultas al crecer en filas (sin N+1).

Corre con: python manage.py test tutoring
"""
from datetime import timedelta

from django.core.cache import cache
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APITestCase

from accounts.models import Account, AvailabilitySlot, TutorProfile
from catalog.models import Subject
from tutoring import services, synthetic
from tutoring.models import Post

LISTS = ['/api/posts/', '/api/tutors/', '/api/categories/', '/api/subjects/']


class QueryBudgetTests(APITestCase):
    def setUp(self):
        cache.clear()
        synthetic.enable()

    def queries(self, url, params=None):
        cache.clear()  # medir la consulta real, no la respuesta en caché
        with CaptureQueriesContext(connection) as ctx:
            r = self.client.get(url, params or {})
        self.assertEqual(r.status_code, 200, url)
        return len(ctx.captured_queries)

    def add_rows(self, n):
        subjects = list(Subject.objects.all()[:3])
        for i in range(n):
            tutor = Account.objects.create(username=f'extra{i}@unal.edu.co', email=f'extra{i}@unal.edu.co',
                                           full_name=f'Tutora extra {i}', faculty='Ingeniería')
            profile = TutorProfile.objects.create(approval_status='APPROVED', account=tutor, bio='Tutora de prueba con bio suficiente.',
                                                  active=True)
            profile.subjects.set(subjects)
            start = timezone.now() + timedelta(days=2 + i)
            AvailabilitySlot.objects.create(tutor_profile=profile, starts_at=start,
                                            ends_at=start + timedelta(hours=2))
            learner = Account.objects.create(username=f'learner{i}@unal.edu.co',
                                             email=f'learner{i}@unal.edu.co', full_name=f'Aprendiz {i}')
            services.create_post(learner, {
                'type': Post.Type.REQUEST, 'subject': subjects[0], 'title': f'Pedido extra {i}',
                'description': '', 'modality': Post.Modality.VIRTUAL, 'place': '', 'price': 10000,
                'capacity': 1, 'starts_at': start + timedelta(days=1),
                'ends_at': start + timedelta(days=1, hours=1),
            })

    def test_public_lists_query_count_does_not_grow_with_rows(self):
        before = {url: self.queries(url) for url in LISTS}
        self.add_rows(5)
        after = {url: self.queries(url) for url in LISTS}
        self.assertEqual(before, after)

    def test_tutor_detail_query_count_does_not_grow_with_its_own_rows(self):
        tutor = Account.objects.filter(tutor_profile__active=True).first()
        before = self.queries(f'/api/accounts/{tutor.pk}/')
        profile = tutor.tutor_profile
        start = timezone.now() + timedelta(days=30)
        for i in range(5):
            AvailabilitySlot.objects.create(tutor_profile=profile, starts_at=start + timedelta(days=i),
                                            ends_at=start + timedelta(days=i, hours=1))
        profile.subjects.add(*Subject.objects.all()[:5])
        after = self.queries(f'/api/accounts/{tutor.pk}/')
        self.assertEqual(before, after)
