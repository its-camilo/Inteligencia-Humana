"""seed_demo: dos ofertas gratuitas futuras con cupo libre para verificar Google Calendar.

Corre con: python manage.py test tutoring
"""
from datetime import timedelta

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone

from accounts.models import Account
from tutoring import synthetic
from tutoring.management.commands._demo_scenarios import CALENDAR_TEST_TITLE
from tutoring.models import Post


class SeedCalendarTestOffersTests(TestCase):
    def setUp(self):
        cache.clear()
        synthetic.enable()

    def calendar_posts(self):
        return Post.objects.filter(title=CALENDAR_TEST_TITLE).order_by('starts_at')

    def local_day(self, days):
        return (timezone.localtime() + timedelta(days=days)).date()

    def test_two_free_future_offers_with_seats_left(self):
        posts = list(self.calendar_posts())
        self.assertEqual(len(posts), 2)
        for post in posts:
            self.assertEqual(post.type, Post.Type.OFFER)
            self.assertEqual(post.status, Post.Status.OPEN)
            self.assertEqual(post.price, 0)
            self.assertGreater(post.capacity, post.responses.count())
            self.assertEqual(post.author.email, 'demo.vrojas@unal.edu.co')
            self.assertEqual(post.ends_at - post.starts_at, timedelta(hours=1))
            self.assertGreater(post.starts_at, timezone.now())

    def test_start_times_are_tomorrow_at_19_and_day_after_at_18_in_bogota(self):
        first, second = self.calendar_posts()
        first_local = timezone.localtime(first.starts_at)
        second_local = timezone.localtime(second.starts_at)
        self.assertEqual(first_local.date(), self.local_day(1))
        self.assertEqual((first_local.hour, first_local.minute), (19, 0))
        self.assertEqual(second_local.date(), self.local_day(2))
        self.assertEqual((second_local.hour, second_local.minute), (18, 0))

    def test_running_seed_again_does_not_duplicate(self):
        synthetic.enable()
        self.assertEqual(self.calendar_posts().count(), 2)

    def test_disabling_demo_data_removes_them(self):
        synthetic.disable()
        self.assertFalse(Post.objects.filter(title=CALENDAR_TEST_TITLE).exists())
        self.assertFalse(Account.objects.filter(email='demo.vrojas@unal.edu.co').exists())
