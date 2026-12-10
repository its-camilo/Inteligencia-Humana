"""Favoritos: seguir tutores y ver sus clases abiertas.

Corre con: python manage.py test accounts
"""
from django.core.cache import cache
from rest_framework.test import APITestCase

from accounts.models import FavoriteTutor, TutorProfile
from config import testing


class FavoriteTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.me = testing.account('yo@unal.edu.co')
        self.tutor = testing.tutor('tutora@unal.edu.co', name='Tutora Uno')
        self.client.force_authenticate(self.me)

    def follow(self, tutor=None):
        return self.client.put(f'/api/tutors/{(tutor or self.tutor).pk}/favorite/')

    def test_follow_list_and_unfollow(self):
        self.assertEqual(self.follow().status_code, 204)
        cards = self.client.get('/api/favorites/').data
        self.assertEqual([c['id'] for c in cards], [str(self.tutor.pk)])
        self.assertEqual(self.client.delete(f'/api/tutors/{self.tutor.pk}/favorite/').status_code, 204)
        self.assertEqual(self.client.get('/api/favorites/').data, [])

    def test_following_twice_is_harmless(self):
        self.follow()
        self.assertEqual(self.follow().status_code, 204)
        self.assertEqual(FavoriteTutor.objects.count(), 1)

    def test_unfollowing_someone_not_followed_is_harmless(self):
        self.assertEqual(self.client.delete(f'/api/tutors/{self.tutor.pk}/favorite/').status_code, 204)

    def test_cannot_follow_yourself(self):
        mine = testing.tutor('yo2@unal.edu.co')
        self.client.force_authenticate(mine)
        r = self.client.put(f'/api/tutors/{mine.pk}/favorite/')
        self.assertEqual((r.status_code, r.data['code']), (400, 'OWN_PROFILE'))

    def test_cannot_follow_someone_who_is_not_an_approved_tutor(self):
        pending = testing.tutor('pendiente@unal.edu.co', approved=False)
        self.assertEqual(self.follow(pending).status_code, 400)
        self.assertEqual(self.follow(testing.account('nadie@unal.edu.co')).status_code, 400)
        self.assertEqual(FavoriteTutor.objects.count(), 0)

    def test_requires_login(self):
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get('/api/favorites/').status_code, 401)
        self.assertEqual(self.client.put(f'/api/tutors/{self.tutor.pk}/favorite/').status_code, 401)

    def test_favorites_are_private_per_person(self):
        self.follow()
        self.client.force_authenticate(testing.account('otra@unal.edu.co'))
        self.assertEqual(self.client.get('/api/favorites/').data, [])

    def test_list_hides_tutors_who_lost_approval_and_keeps_the_follow(self):
        self.follow()
        TutorProfile.objects.filter(account=self.tutor).update(approval_status='REJECTED')
        self.assertEqual(self.client.get('/api/favorites/').data, [])
        self.assertEqual(FavoriteTutor.objects.count(), 1)

    def test_most_recent_favorite_first(self):
        second = testing.tutor('segunda@unal.edu.co', name='Tutora Dos')
        self.follow()
        self.follow(second)
        self.assertEqual([c['id'] for c in self.client.get('/api/favorites/').data], [str(second.pk), str(self.tutor.pk)])

    def test_open_offers_of_followed_tutors_only(self):
        other = testing.tutor('otra@unal.edu.co')
        mine, theirs = testing.offer(self.tutor, days=3), testing.offer(other, days=4)
        self.assertEqual(self.client.get('/api/favorites/offers/').data, [])
        self.follow()
        ids = [p['id'] for p in self.client.get('/api/favorites/offers/').data]
        self.assertEqual(ids, [str(mine.pk)])
        self.assertNotIn(str(theirs.pk), ids)

    def test_full_offers_are_not_listed(self):
        offer = testing.offer(self.tutor, days=3, capacity=1)
        self.follow()
        self.client.force_authenticate(testing.account('aprendiz@unal.edu.co'))
        self.client.post(f'/api/posts/{offer.pk}/responses/', {'message': ''}, format='json')
        self.client.force_authenticate(self.me)
        self.assertEqual(self.client.get('/api/favorites/offers/').data, [])
