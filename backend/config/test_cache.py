"""Caché del servidor (config/cache.py): aciertos, exclusiones e invalidación.

Corre con: python manage.py test config
"""
from contextlib import contextmanager
from datetime import timedelta

from django.core.cache import cache
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APITestCase

from accounts.models import Account, TutorProfile
from catalog.models import Category, Subject
from tutoring import synthetic
from tutoring.models import Post


class CacheTestCase(APITestCase):
    def setUp(self):
        cache.clear()
        self.category = Category.objects.create(name='Académico')
        self.calculo = Subject.objects.create(category=self.category, name='Cálculo diferencial')
        self.programacion = Subject.objects.create(category=self.category, name='Programación')
        self.learner = self.account('ana', 'Ana Pérez')
        self.tutor = self.account('beto', 'Beto Ruiz')
        tp = TutorProfile.objects.create(approval_status='APPROVED', account=self.tutor, bio='Monitor de cálculo.', active=True)
        tp.subjects.set([self.calculo])
        self.start = timezone.now() + timedelta(days=2)

    def account(self, user, name):
        email = f'{user}@unal.edu.co'
        return Account.objects.create(username=email, email=email, full_name=name)

    def as_user(self, account):
        self.client.force_authenticate(account)
        return self.client

    def anonymous(self):
        self.client.force_authenticate(None)
        return self.client

    @contextmanager
    def no_content_queries(self):
        """Falla si la petición toca tablas de datos. Ignora django_session (middleware de sesión)."""
        with CaptureQueriesContext(connection) as ctx:
            yield
        content = [q['sql'] for q in ctx.captured_queries if 'django_session' not in q['sql'] and 'SAVEPOINT' not in q['sql']]
        self.assertEqual(content, [], 'la respuesta no debía consultar la base')

    def make_post(self, **extra):
        start = self.start + timedelta(hours=extra.pop('hours', 0))
        data = {'author': self.learner, 'type': Post.Type.REQUEST, 'subject': self.calculo,
                'title': 'Integrales por partes', 'modality': Post.Modality.VIRTUAL, 'price': 0,
                'starts_at': start, 'ends_at': start + timedelta(hours=1), **extra}
        return Post.objects.create(**data)


class CatalogCacheTests(CacheTestCase):
    def test_catalog_is_served_from_memory_and_marked_public(self):
        first = self.anonymous().get('/api/subjects/')
        self.assertEqual(first.status_code, 200)
        self.assertIn('public', first['Cache-Control'])
        self.assertIn('max-age=3600', first['Cache-Control'])
        with self.no_content_queries():
            second = self.anonymous().get('/api/subjects/')
        self.assertEqual(second.data, first.data)

    def test_categories_are_cached_too(self):
        self.anonymous().get('/api/categories/')
        with self.no_content_queries():
            self.assertEqual(self.anonymous().get('/api/categories/').data[0]['name'], 'Académico')

    def test_catalog_cache_is_invalidated_after_model_change(self):
        from catalog.models import Category

        first = self.anonymous().get('/api/categories/').data
        cat = Category.objects.get(pk=first[0]['id'])
        cat.name = 'Actualizado'
        cat.save(update_fields=['name'])
        second = self.anonymous().get('/api/categories/').data
        self.assertEqual(second[0]['name'], 'Actualizado')


class PublicListCacheTests(CacheTestCase):
    def test_anonymous_board_is_served_from_cache(self):
        self.make_post()
        first = self.anonymous().get('/api/posts/')
        self.assertEqual(len(first.data), 1)
        with self.no_content_queries():
            self.assertEqual(len(self.anonymous().get('/api/posts/').data), 1)

    def test_normalized_text_shares_one_cache_entry(self):
        self.make_post()
        self.anonymous().get('/api/posts/', {'text': 'calculo'})
        with self.no_content_queries():
            r = self.anonymous().get('/api/posts/', {'text': '  CÁLCULO '})
        self.assertEqual(len(r.data), 1)

    def test_authenticated_requests_never_use_the_shared_cache(self):
        self.make_post()
        self.anonymous().get('/api/posts/')                       # entrada compartida: 1 publicación
        self.make_post(title='Límites', hours=1)                  # cambio directo en la base, sin invalidar
        self.assertEqual(len(self.as_user(self.learner).get('/api/posts/').data), 2)
        self.assertEqual(len(self.anonymous().get('/api/posts/').data), 1)  # la compartida sigue vieja

    def test_author_filter_is_never_cached(self):
        self.make_post()
        params = {'author_id': self.learner.pk}
        self.anonymous().get('/api/posts/', params)
        self.make_post(title='Límites', hours=1)
        self.assertEqual(len(self.anonymous().get('/api/posts/', params).data), 2)

    def test_tutor_search_is_cached_for_anonymous_only(self):
        self.anonymous().get('/api/tutors/', {'text': 'calculo'})
        with self.no_content_queries():
            r = self.anonymous().get('/api/tutors/', {'text': 'calculo'})
        self.assertEqual([t['full_name'] for t in r.data], ['Beto Ruiz'])
        before = len(self.as_user(self.learner).get('/api/tutors/', {'text': 'calculo'}).data)
        self.assertEqual(before, 1)


class InvalidationTests(CacheTestCase):
    def test_creating_a_post_invalidates_the_board(self):
        self.assertEqual(self.anonymous().get('/api/posts/').data, [])
        body = {'type': 'REQUEST', 'subject_id': self.calculo.pk, 'title': 'Derivadas implícitas',
                'modality': 'VIRTUAL', 'price': 15000, 'capacity': 1,
                'starts_at': self.start.isoformat(), 'ends_at': (self.start + timedelta(hours=1)).isoformat()}
        self.as_user(self.learner).post('/api/posts/', body, format='json')
        self.assertEqual(len(self.anonymous().get('/api/posts/').data), 1)

    def test_responding_updates_the_response_count(self):
        post = self.make_post()
        self.assertEqual(self.anonymous().get('/api/posts/').data[0]['response_count'], 0)
        message = 'Llevo dos semestres como monitor de este curso.'
        self.as_user(self.tutor).post(f'/api/posts/{post.pk}/responses/', {'message': message}, format='json')
        self.assertEqual(self.anonymous().get('/api/posts/').data[0]['response_count'], 1)

    def test_cancelling_a_post_removes_it_from_the_board(self):
        post = self.make_post()
        self.assertEqual(len(self.anonymous().get('/api/posts/').data), 1)
        self.as_user(self.learner).post(f'/api/posts/{post.pk}/cancel/')
        self.assertEqual(self.anonymous().get('/api/posts/').data, [])

    def test_accepting_a_response_updates_the_board(self):
        post = self.make_post()
        self.as_user(self.tutor).post(f'/api/posts/{post.pk}/responses/',
                                      {'message': 'Llevo dos semestres como monitor de este curso.'}, format='json')
        self.assertEqual(self.anonymous().get('/api/posts/').data[0]['status'], 'OPEN')
        rid = self.as_user(self.learner).get(f'/api/posts/{post.pk}/responses/').data[0]['id']
        self.as_user(self.learner).post(f'/api/responses/{rid}/accept/')
        self.assertEqual(self.anonymous().get('/api/posts/').data, [])  # ya no está abierta

    def test_updating_the_tutor_profile_refreshes_tutor_search(self):
        self.assertEqual(self.anonymous().get('/api/tutors/', {'text': 'guitarra'}).data, [])
        body = {'bio': 'Enseño guitarra desde cero.', 'active': True,
                'subject_ids': [str(self.calculo.pk)], 'availability': []}
        self.as_user(self.tutor).put('/api/accounts/me/tutor-profile/', body, format='json')
        found = self.anonymous().get('/api/tutors/', {'text': 'guitarra'}).data
        self.assertEqual([t['full_name'] for t in found], ['Beto Ruiz'])

    def test_toggling_synthetic_data_invalidates_the_board(self):
        before = len(self.anonymous().get('/api/posts/').data)
        synthetic.enable()
        after = len(self.anonymous().get('/api/posts/').data)
        self.assertGreater(after, before)
        synthetic.disable()
        self.assertEqual(len(self.anonymous().get('/api/posts/').data), before)
