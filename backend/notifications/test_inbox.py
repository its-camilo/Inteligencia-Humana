"""Centro de notificaciones dentro de la app. Corre con: python manage.py test notifications"""
from datetime import timedelta
from io import StringIO

from django.core.cache import cache
from django.core.management import call_command
from django.utils import timezone
from rest_framework.test import APITestCase

from config import testing
from notifications import inbox
from notifications.models import InAppNotification
from tutoring import scheduling, services
from tutoring.models import Post, PostResponse

K = InAppNotification.Kind


def kinds(account):
    return list(InAppNotification.objects.filter(recipient=account).order_by('id').values_list('kind', flat=True))


class Base(APITestCase):
    def setUp(self):
        cache.clear()
        self.subj = testing.subject()
        start, end = testing.in_days(4, 9), testing.in_days(4, 12)
        self.tutor = testing.tutor('tutor@unal.edu.co', [self.subj], slots=[(start, end)], name='Tutora Uno')
        self.tutor2 = testing.tutor('tutor2@unal.edu.co', [self.subj], name='Tutor Dos')
        self.learner = testing.account('aprendiz@unal.edu.co', 'Aprendiz Uno')
        self.start = testing.in_days(4, 10)

    def direct_request(self):
        return services.create_direct_request(self.learner, self.tutor, {
            'subject': self.subj, 'title': 'Cálculo', 'description': '', 'modality': Post.Modality.VIRTUAL, 'place': '',
            'price': 10000, 'starts_at': self.start, 'ends_at': self.start + timedelta(hours=1)})

    def open_request(self):
        return services.create_post(self.learner, {
            'type': Post.Type.REQUEST, 'subject': self.subj, 'title': 'Necesito álgebra', 'description': '',
            'modality': Post.Modality.VIRTUAL, 'place': '', 'price': 10000, 'capacity': 1,
            'starts_at': self.start, 'ends_at': self.start + timedelta(hours=1)})


class EventTests(Base):
    def test_direct_request_notifies_the_tutor_and_answers_notify_the_student(self):
        post = self.direct_request()
        self.assertEqual(kinds(self.tutor), [K.REQUEST_RECEIVED])
        self.assertEqual(kinds(self.learner), [])
        services.answer_direct_request(self.tutor, post.pk, True)
        self.assertEqual(kinds(self.learner), [K.REQUEST_ACCEPTED])

    def test_declined_direct_request(self):
        post = self.direct_request()
        services.answer_direct_request(self.tutor, post.pk, False)
        self.assertEqual(kinds(self.learner), [K.REQUEST_DECLINED])

    def test_application_and_choice(self):
        post = self.open_request()
        a = services.respond(self.tutor, post.pk, 'Puedo ayudarte con álgebra, la enseño hace dos años.')
        services.respond(self.tutor2, post.pk, 'También puedo ayudarte, tengo experiencia previa.')
        self.assertEqual(kinds(self.learner), [K.APPLICATION_RECEIVED, K.APPLICATION_RECEIVED])
        services.accept(self.learner, a.pk)
        self.assertEqual(kinds(self.tutor), [K.APPLICATION_ACCEPTED])
        self.assertEqual(kinds(self.tutor2), [K.APPLICATION_NOT_CHOSEN])

    def test_offer_seat_notifies_the_tutor(self):
        post = testing.offer(self.tutor, days=5, hour=9, capacity=2)
        services.respond(self.learner, post.pk, '')
        self.assertEqual(kinds(self.tutor), [K.SEAT_TAKEN])

    def test_cancellation_notifies_the_other_side_but_not_who_cancelled(self):
        session = testing.scheduled_session(self.tutor, self.learner)
        services.cancel_session(self.learner, session.pk)
        self.assertIn(K.SESSION_CANCELLED, kinds(self.tutor))
        self.assertNotIn(K.SESSION_CANCELLED, kinds(self.learner))

    def test_post_cancel_notifies_participants(self):
        session = testing.scheduled_session(self.tutor, self.learner)
        services.cancel_post(self.tutor, session.post_id)
        self.assertIn(K.SESSION_CANCELLED, kinds(self.learner))
        self.assertNotIn(K.SESSION_CANCELLED, kinds(self.tutor))

    def test_learner_leaving_and_waitlist(self):
        other = testing.account('otro@unal.edu.co', 'Otro')
        post = testing.offer(self.tutor, days=5, hour=9, capacity=1)
        services.respond(self.learner, post.pk, '')
        scheduling.join_waitlist(other, post.pk)
        scheduling.leave_offer(self.learner, post.pk)
        self.assertEqual(kinds(other), [K.WAITLIST_PROMOTED])
        self.assertIn(K.SESSION_CANCELLED, kinds(self.tutor))  # se quedó sin aprendices, hasta que entró el siguiente

    def test_two_learners_one_leaves_notifies_the_tutor(self):
        other = testing.account('otro@unal.edu.co', 'Otro')
        post = testing.offer(self.tutor, days=5, hour=9, capacity=2)
        services.respond(self.learner, post.pk, '')
        services.respond(other, post.pk, '')
        scheduling.leave_offer(self.learner, post.pk)
        self.assertIn(K.LEARNER_LEFT, kinds(self.tutor))

    def test_reschedule_notifies_both(self):
        session = testing.scheduled_session(self.tutor, self.learner)
        new = testing.in_days(6, 15)
        proposal = scheduling.propose_reschedule(self.learner, session.pk, new, new + timedelta(hours=1))
        scheduling.answer_reschedule(self.tutor, proposal.pk, True)
        self.assertIn(K.SESSION_RESCHEDULED, kinds(self.tutor))
        self.assertIn(K.SESSION_RESCHEDULED, kinds(self.learner))

    def test_texts_never_include_email_or_phone(self):
        self.learner.phone = '3001234567'
        self.learner.save()
        self.direct_request()
        text = ' '.join(f'{n.title} {n.body}' for n in InAppNotification.objects.all())
        self.assertNotIn('@', text)
        self.assertNotIn('3001234567', text)


class ReminderTests(Base):
    def setUp(self):
        super().setUp()
        self.session = testing.scheduled_session(self.tutor, self.learner, days=2, hour=10)
        self.start = self.session.post.starts_at

    def test_24h_reminder_only_inside_its_window_and_only_once(self):
        self.assertEqual(inbox.send_due_reminders(now=self.start - timedelta(hours=30)), 0)
        self.assertEqual(inbox.send_due_reminders(now=self.start - timedelta(hours=23)), 2)
        self.assertEqual(inbox.send_due_reminders(now=self.start - timedelta(hours=22)), 0)
        self.assertEqual(kinds(self.learner), [K.REMINDER_24H])

    def test_session_booked_with_little_notice_gets_no_tomorrow_reminder(self):
        self.assertEqual(inbox.send_due_reminders(now=self.start - timedelta(hours=10)), 0)

    def test_1h_reminder(self):
        self.assertEqual(inbox.send_due_reminders(now=self.start - timedelta(minutes=40)), 2)
        self.assertEqual(kinds(self.tutor), [K.SEAT_TAKEN, K.REMINDER_1H])

    def test_no_reminders_for_cancelled_or_started_sessions(self):
        self.assertEqual(inbox.send_due_reminders(now=self.start + timedelta(minutes=1)), 0)
        services.cancel_session(self.learner, self.session.pk)
        self.assertEqual(inbox.send_due_reminders(now=self.start - timedelta(minutes=40)), 0)

    def test_new_time_after_reschedule_gets_its_own_reminder(self):
        inbox.send_due_reminders(now=self.start - timedelta(minutes=40))
        new = self.start + timedelta(days=1)
        proposal = scheduling.propose_reschedule(self.learner, self.session.pk, new, new + timedelta(hours=1))
        scheduling.answer_reschedule(self.tutor, proposal.pk, True)
        self.assertEqual(inbox.send_due_reminders(now=new - timedelta(minutes=30)), 2)

    def test_command_creates_reminders_without_gmail_configured(self):
        Post.objects.filter(pk=self.session.post_id).update(starts_at=timezone.now() + timedelta(minutes=30),
                                                            ends_at=timezone.now() + timedelta(minutes=90))
        out = StringIO()
        call_command('send_due_notifications', stdout=out)
        self.assertIn('Recordatorios dentro de la app: 2', out.getvalue())


class ApiTests(Base):
    def test_list_counts_unread_and_marks_read(self):
        self.direct_request()
        self.client.force_authenticate(self.tutor)
        data = self.client.get('/api/notifications/').data
        self.assertEqual((data['unread_count'], len(data['results'])), (1, 1))
        item = data['results'][0]
        self.assertEqual((item['kind'], item['read']), ('REQUEST_RECEIVED', False))
        self.assertEqual(self.client.get('/api/notifications/unread-count/').data, {'count': 1})
        self.assertEqual(self.client.post(f'/api/notifications/{item["id"]}/read/').data['read'], True)
        self.assertEqual(self.client.post(f'/api/notifications/{item["id"]}/read/').status_code, 200)  # idempotente
        self.assertEqual(self.client.get('/api/notifications/unread-count/').data, {'count': 0})

    def test_read_all(self):
        self.direct_request()
        post = self.open_request()
        services.respond(self.tutor, post.pk, 'Puedo ayudarte con álgebra, la enseño hace dos años.')
        self.client.force_authenticate(self.tutor)
        self.assertEqual(self.client.post('/api/notifications/read-all/').status_code, 204)
        self.assertEqual(self.client.get('/api/notifications/unread-count/').data, {'count': 0})
        self.client.force_authenticate(self.learner)
        self.assertEqual(self.client.get('/api/notifications/unread-count/').data, {'count': 1})  # los míos no se tocan

    def test_cannot_read_someone_elses(self):
        self.direct_request()
        item = InAppNotification.objects.get()
        self.client.force_authenticate(self.learner)
        self.assertEqual(self.client.post(f'/api/notifications/{item.pk}/read/').status_code, 404)
        self.assertIsNone(InAppNotification.objects.get().read_at)
        self.assertEqual(self.client.get('/api/notifications/').data['results'], [])

    def test_requires_login(self):
        for url in ('/api/notifications/', '/api/notifications/unread-count/'):
            self.assertEqual(self.client.get(url).status_code, 401)
        self.assertEqual(self.client.post('/api/notifications/read-all/').status_code, 401)

    def test_listing_creates_my_due_reminders(self):
        session = testing.scheduled_session(self.tutor, self.learner, days=2, hour=10)
        Post.objects.filter(pk=session.post_id).update(starts_at=timezone.now() + timedelta(minutes=30),
                                                       ends_at=timezone.now() + timedelta(minutes=90))
        self.client.force_authenticate(self.learner)
        self.assertEqual(self.client.get('/api/notifications/unread-count/').data, {'count': 1})
        self.assertEqual(kinds(self.learner), [K.REMINDER_1H])
        self.assertNotIn(K.REMINDER_1H, kinds(self.tutor))  # solo se crean los de quien abre la lista

    def test_failure_creating_a_notice_never_breaks_the_action(self):
        from unittest import mock
        with mock.patch('notifications.inbox.push', side_effect=RuntimeError('boom')):
            with self.assertLogs('notifications.receivers', level='ERROR'):
                post = self.direct_request()
        self.assertEqual(Post.objects.filter(pk=post.pk).count(), 1)
        self.assertEqual(PostResponse.objects.count(), 0)
