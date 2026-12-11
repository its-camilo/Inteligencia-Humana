"""Recordatorios al unirse tarde a una tutoría."""
from datetime import timedelta

from django.utils import timezone
from rest_framework.test import APITestCase

from config import testing
from notifications import inbox, services
from notifications.models import InAppNotification, Notification
from tutoring import services as tutoring_services

K = InAppNotification.Kind
NK = Notification.Kind


class LateJoinReminderTests(APITestCase):
    def setUp(self):
        self.tutor = testing.tutor('tutor@unal.edu.co', name='Tutora')
        self.learner = testing.account('late@unal.edu.co', 'Aprendiz')

    def test_join_between_24h_and_1h_gets_only_one_hour_reminder(self):
        start = timezone.now() + timedelta(hours=10)
        post = testing.offer(self.tutor, price=0)
        post.starts_at = start
        post.ends_at = start + timedelta(hours=1)
        post.save(update_fields=['starts_at', 'ends_at'])
        tutoring_services.respond(self.learner, post.pk, '', charge=False)
        session = post.sessions.get()
        Notification.objects.filter(session=session).delete()
        InAppNotification.objects.all().delete()
        now = timezone.now()
        services.notify_scheduled(session.pk, [self.learner.pk], now=now)
        kinds = set(Notification.objects.filter(recipient=self.learner).values_list('kind', flat=True))
        self.assertNotIn(NK.REMINDER_24H, kinds)
        self.assertIn(NK.REMINDER_1H, kinds)
        self.assertEqual(inbox.send_due_reminders(now=now, account=self.learner), 0)

    def test_join_under_one_hour_gets_immediate_reminder_email_and_in_app(self):
        start = timezone.now() + timedelta(minutes=45)
        post = testing.offer(self.tutor, price=0)
        post.starts_at = start
        post.ends_at = start + timedelta(hours=1)
        post.save(update_fields=['starts_at', 'ends_at'])
        tutoring_services.respond(self.learner, post.pk, '', charge=False)
        session = post.sessions.get()
        now = timezone.now()
        reminder = Notification.objects.get(session=session, recipient=self.learner, kind=NK.REMINDER_1H)
        self.assertLessEqual(reminder.send_at, now + timedelta(seconds=5))
        self.assertIn(K.REMINDER_1H, list(
            InAppNotification.objects.filter(recipient=self.learner).values_list('kind', flat=True)))
        self.assertEqual(inbox.send_due_reminders(now=now, account=self.learner), 0)  # idempotente