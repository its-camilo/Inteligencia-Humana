"""Punto 5: las reseñas ocultas no cuentan en el promedio ni en el conteo del tutor; al restaurarlas, vuelven a contar.

Correr con: DB_ENGINE=sqlite python manage.py test reviews.test_hidden_counts
"""
from django.core.cache import cache
from rest_framework.test import APITestCase

from config import testing
from reviews.models import Review


class HiddenReviewCountsTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.tutor = testing.tutor('conteo@unal.edu.co', name='Tutora Conteo')
        a, b = testing.account('a@unal.edu.co'), testing.account('b@unal.edu.co')
        self.good = Review.objects.create(session=testing.scheduled_session(self.tutor, a, price=0), reviewer=a,
                                          tutor=self.tutor, rating=5)
        self.hidden = Review.objects.create(session=testing.scheduled_session(self.tutor, b, price=0, days=4),
                                            reviewer=b, tutor=self.tutor, rating=1, status=Review.Status.HIDDEN,
                                            moderation_reason='Ofensiva')

    def card(self):
        row = next(x for x in self.client.get('/api/tutors/').data if x['id'] == str(self.tutor.pk))
        return row['rating_avg'], row['rating_count']

    def test_search_card_ignores_the_hidden_review(self):
        self.assertEqual(self.card(), (5.0, 1))

    def test_public_profile_ignores_the_hidden_review(self):
        r = self.client.get(f'/api/accounts/{self.tutor.pk}/')
        self.assertEqual((r.data['rating_avg'], r.data['rating_count']), (5.0, 1))

    def test_reviews_endpoint_average_and_count_ignore_it(self):
        r = self.client.get(f'/api/tutors/{self.tutor.pk}/reviews/')
        self.assertEqual((r.data['average'], r.data['count']), (5.0, 1))
        self.assertEqual([x['rating'] for x in r.data['results']], [5])

    def test_restoring_brings_it_back_into_average_and_count(self):
        Review.objects.filter(pk=self.hidden.pk).update(status=Review.Status.VISIBLE, moderation_reason='')
        cache.clear()
        self.assertEqual(self.card(), (3.0, 2))
        r = self.client.get(f'/api/tutors/{self.tutor.pk}/reviews/')
        self.assertEqual((r.data['average'], r.data['count']), (3.0, 2))

    def test_hiding_the_only_review_leaves_no_average(self):
        Review.objects.filter(pk=self.good.pk).update(status=Review.Status.HIDDEN)
        cache.clear()
        self.assertEqual(self.card(), (None, 0))
