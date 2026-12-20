"""Paginación opcional de /api/posts/ y /api/tutors/ (issue #89).

Corre con: DB_ENGINE=sqlite python manage.py test tutoring.test_pagination
"""
from datetime import timedelta

from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APITestCase

from accounts.models import Account, TutorProfile
from catalog.models import Category, Subject
from config.errors import DomainError
from config.pagination import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE, page_request
from tutoring import services
from tutoring.models import Post


class PageRequestTests(APITestCase):
    def test_no_page_params_means_no_pagination(self):
        self.assertIsNone(page_request({}))
        self.assertIsNone(page_request({'type': 'OFFER', 'text': 'cálculo'}))

    def test_defaults_and_cap(self):
        self.assertEqual(tuple(page_request({'page': '3'})), (3, DEFAULT_PAGE_SIZE))
        self.assertEqual(tuple(page_request({'page': '', 'page_size': ''})), (1, DEFAULT_PAGE_SIZE))
        self.assertEqual(tuple(page_request({'page_size': '5'})), (1, 5))
        self.assertEqual(page_request({'page_size': str(MAX_PAGE_SIZE * 10)}).size, MAX_PAGE_SIZE)

    def test_invalid_values_are_refused(self):
        for params in ({'page': '0'}, {'page': '-2'}, {'page': 'uno'}, {'page': '1.5'},
                       {'page_size': '0'}, {'page_size': 'mil'}):
            with self.assertRaises(DomainError, msg=repr(params)) as ctx:
                page_request(params)
            self.assertEqual(ctx.exception.code, 'INVALID')


class PagedPostsTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.subject = Subject.objects.create(category=Category.objects.create(name='Académico'), name='Cálculo')
        self.learner = Account.objects.create(username='ana@unal.edu.co', email='ana@unal.edu.co', full_name='Ana')
        self.first_start = timezone.now() + timedelta(days=2)

    def add_posts(self, n):
        for i in range(n):
            start = self.first_start + timedelta(hours=i)
            services.create_post(self.learner, {
                'type': Post.Type.REQUEST, 'subject': self.subject, 'title': f'Clase {i:02d}',
                'description': '', 'modality': Post.Modality.VIRTUAL, 'place': '', 'price': 0,
                'capacity': 1, 'starts_at': start, 'ends_at': start + timedelta(hours=1),
            })

    def titles(self, response):
        return [row['title'] for row in response.data['results']]

    def test_without_page_params_the_answer_is_still_the_full_list(self):
        self.add_posts(3)
        response = self.client.get('/api/posts/')
        self.assertEqual(response.status_code, 200)
        self.assertIsInstance(response.data, list)
        self.assertEqual(len(response.data), 3)

    def test_page_params_return_count_and_the_requested_slice(self):
        self.add_posts(5)
        response = self.client.get('/api/posts/', {'page': 2, 'page_size': 2})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['count'], 5)
        self.assertEqual(response.data['page'], 2)
        self.assertEqual(response.data['page_size'], 2)
        self.assertEqual(self.titles(response), ['Clase 02', 'Clase 03'])

    def test_pages_cover_every_post_once_in_order(self):
        self.add_posts(7)
        seen = []
        for page in range(1, 5):
            seen += self.titles(self.client.get('/api/posts/', {'page': page, 'page_size': 2}))
        self.assertEqual(seen, [f'Clase {i:02d}' for i in range(7)])

    def test_page_beyond_the_last_one_is_empty_but_counts_everything(self):
        self.add_posts(2)
        response = self.client.get('/api/posts/', {'page': 9})
        self.assertEqual(response.data['results'], [])
        self.assertEqual(response.data['count'], 2)

    def test_page_size_is_capped_and_default_is_twenty(self):
        self.add_posts(1)
        self.assertEqual(self.client.get('/api/posts/', {'page_size': 500}).data['page_size'], MAX_PAGE_SIZE)
        self.assertEqual(self.client.get('/api/posts/', {'page': 1}).data['page_size'], DEFAULT_PAGE_SIZE)

    def test_filters_apply_before_counting(self):
        self.add_posts(4)
        response = self.client.get('/api/posts/', {'text': 'clase 03', 'page': 1})
        self.assertEqual(response.data['count'], 1)
        self.assertEqual(self.titles(response), ['Clase 03'])

    def test_each_page_is_cached_on_its_own(self):
        self.add_posts(3)
        first = self.client.get('/api/posts/', {'page': 1, 'page_size': 1})
        second = self.client.get('/api/posts/', {'page': 2, 'page_size': 1})
        self.assertNotEqual(self.titles(first), self.titles(second))

    def test_bad_page_is_a_400_with_the_usual_error_shape(self):
        response = self.client.get('/api/posts/', {'page': 0})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data['code'], 'INVALID')


class PagedTutorsTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.subject = Subject.objects.create(category=Category.objects.create(name='Académico'), name='Cálculo')
        for name in ('Carla', 'Ana', 'Beatriz', 'Diana', 'Elena'):
            account = Account.objects.create(username=f'{name.lower()}@unal.edu.co',
                                             email=f'{name.lower()}@unal.edu.co', full_name=name)
            profile = TutorProfile.objects.create(approval_status='APPROVED', account=account, active=True)
            profile.subjects.set([self.subject])

    def names(self, response):
        return [row['full_name'] for row in response.data['results']]

    def test_without_page_params_the_answer_is_still_the_full_list(self):
        response = self.client.get('/api/tutors/')
        self.assertIsInstance(response.data, list)
        self.assertEqual(len(response.data), 5)

    def test_pages_are_sorted_by_name_and_count_every_tutor(self):
        first = self.client.get('/api/tutors/', {'page': 1, 'page_size': 2})
        last = self.client.get('/api/tutors/', {'page': 3, 'page_size': 2})
        self.assertEqual(first.data['count'], 5)
        self.assertEqual(self.names(first), ['Ana', 'Beatriz'])
        self.assertEqual(self.names(last), ['Elena'])

    def test_subject_filter_counts_only_matching_tutors(self):
        other = Subject.objects.create(category=self.subject.category, name='Física')
        Account.objects.filter(full_name='Ana').first().tutor_profile.subjects.set([other])
        response = self.client.get('/api/tutors/', {'subject_id': self.subject.pk, 'page': 1, 'page_size': 10})
        self.assertEqual(response.data['count'], 4)
        self.assertNotIn('Ana', self.names(response))

    def test_bad_page_size_is_a_400(self):
        response = self.client.get('/api/tutors/', {'page_size': -1})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data['code'], 'INVALID')
