"""Cierre de sesión: programada → realizada, automático o confirmado por las dos partes.

Corre con: python manage.py test tutoring
"""
from datetime import timedelta
from io import StringIO

from django.core.cache import cache
from django.core.management import call_command
from django.utils import timezone
from rest_framework.test import APITestCase

from config import testing
from config.errors import DomainError
from tutoring import lifecycle, services
from tutoring.models import Post, TutoringSession


class LifecycleBase(APITestCase):
    def setUp(self):
        cache.clear()
        self.tutor = testing.tutor('tutor@unal.edu.co', name='Tutora Uno')
        self.learner = testing.account('aprendiz@unal.edu.co', 'Aprendiz Uno')
        self.session = testing.scheduled_session(self.tutor, self.learner)

    def reload(self):
        return TutoringSession.objects.get(pk=self.session.pk)

    def started(self):
        """La tutoría ya empezó pero no terminó."""
        now = timezone.now()
        Post.objects.filter(pk=self.session.post_id).update(starts_at=now - timedelta(minutes=10),
                                                            ends_at=now + timedelta(minutes=50))

    def confirm(self, user):
        self.client.force_authenticate(user)
        return self.client.post(f'/api/sessions/{self.session.pk}/confirm/')


class AutomaticCompletionTests(LifecycleBase):
    def test_future_session_stays_scheduled(self):
        self.assertEqual(lifecycle.complete_due_sessions(), 0)
        self.assertEqual(self.reload().status, 'SCHEDULED')

    def test_session_completes_after_its_end_time(self):
        testing.move_to_past(self.session)
        self.assertEqual(lifecycle.complete_due_sessions(), 1)
        s = self.reload()
        self.assertEqual((s.status, s.completion), ('COMPLETED', 'AUTO'))
        self.assertIsNotNone(s.completed_at)

    def test_running_it_twice_changes_nothing_the_second_time(self):
        testing.move_to_past(self.session)
        lifecycle.complete_due_sessions()
        first = self.reload().completed_at
        self.assertEqual(lifecycle.complete_due_sessions(), 0)
        self.assertEqual(self.reload().completed_at, first)

    def test_in_progress_session_is_not_closed(self):
        self.started()
        lifecycle.complete_due_sessions()
        self.assertEqual(self.reload().status, 'SCHEDULED')

    def test_cancelled_session_is_never_completed(self):
        services.cancel_session(self.learner, self.session.pk)
        testing.move_to_past(self.session)
        lifecycle.complete_due_sessions()
        self.assertEqual(self.reload().status, 'CANCELLED')

    def test_agenda_closes_finished_sessions_when_opened(self):
        testing.move_to_past(self.session)
        self.client.force_authenticate(self.learner)
        row = self.client.get('/api/sessions/mine/').data[0]
        self.assertEqual((row['status'], row['completion']), ('COMPLETED', 'AUTO'))
        self.assertIsNotNone(row['completed_at'])

    def test_completed_session_counts_as_tutor_reputation(self):
        testing.move_to_past(self.session)
        self.client.force_authenticate(self.learner)
        self.client.get('/api/sessions/mine/')
        self.client.force_authenticate(None)
        card = self.client.get(f'/api/accounts/{self.tutor.pk}/').data
        self.assertEqual(card['completed_tutorings'], 1)

    def test_close_sessions_command(self):
        testing.move_to_past(self.session)
        out = StringIO()
        call_command('close_sessions', stdout=out)
        self.assertIn('Tutorías cerradas: 1', out.getvalue())
        self.assertEqual(self.reload().status, 'COMPLETED')


class ConfirmationTests(LifecycleBase):
    def test_cannot_confirm_before_it_starts(self):
        r = self.confirm(self.learner)
        self.assertEqual((r.status_code, r.data['code']), (400, 'TOO_EARLY'))
        self.assertEqual(self.reload().status, 'SCHEDULED')

    def test_one_side_confirming_is_not_enough(self):
        self.started()
        self.assertEqual(self.confirm(self.learner).status_code, 204)
        self.assertEqual(self.reload().status, 'SCHEDULED')
        row = self.client.get('/api/sessions/mine/').data[0]
        self.assertTrue(row['i_confirmed'])

    def test_both_sides_confirming_completes_it_before_the_end_time(self):
        self.started()
        self.confirm(self.learner)
        self.confirm(self.tutor)
        s = self.reload()
        self.assertEqual((s.status, s.completion), ('COMPLETED', 'CONFIRMED'))
        self.assertIsNotNone(s.completed_at)

    def test_order_of_confirmation_does_not_matter(self):
        self.started()
        self.confirm(self.tutor)
        self.confirm(self.learner)
        self.assertEqual(self.reload().completion, 'CONFIRMED')

    def test_confirming_twice_is_harmless_and_does_not_complete_alone(self):
        self.started()
        self.confirm(self.learner)
        self.assertEqual(self.confirm(self.learner).status_code, 204)
        self.assertEqual(self.reload().status, 'SCHEDULED')

    def test_confirming_an_already_completed_session_is_harmless(self):
        testing.move_to_past(self.session)
        self.assertEqual(self.confirm(self.learner).status_code, 204)
        self.assertEqual(self.reload().completion, 'AUTO')

    def test_outsider_cannot_confirm(self):
        self.started()
        r = self.confirm(testing.account('intruso@unal.edu.co'))
        self.assertEqual(r.status_code, 403)
        self.assertFalse(self.reload().participants.filter(confirmed_at__isnull=False).exists())

    def test_cannot_confirm_a_cancelled_session(self):
        services.cancel_session(self.tutor, self.session.pk)  # antes de empezar: una clase en curso no se cancela
        self.started()
        r = self.confirm(self.learner)
        self.assertEqual((r.status_code, r.data['code']), (400, 'STATE'))

    def test_group_class_completes_with_tutor_and_one_learner(self):
        post = testing.offer(self.tutor, days=5, capacity=3)
        second, third = testing.account('b@unal.edu.co'), testing.account('c@unal.edu.co')
        for who in (self.learner, second, third):
            services.respond(who, post.pk, '')
        group = post.sessions.get()
        now = timezone.now()
        Post.objects.filter(pk=post.pk).update(starts_at=now - timedelta(minutes=5), ends_at=now + timedelta(minutes=55))
        for who in (self.tutor, second):
            self.client.force_authenticate(who)
            self.client.post(f'/api/sessions/{group.pk}/confirm/')
        group.refresh_from_db()
        self.assertEqual((group.status, group.completion), ('COMPLETED', 'CONFIRMED'))

    def test_learners_alone_do_not_complete_a_group_class(self):
        post = testing.offer(self.tutor, days=5, capacity=3)
        a, b = testing.account('b@unal.edu.co'), testing.account('c@unal.edu.co')
        for who in (a, b):
            services.respond(who, post.pk, '')
        group = post.sessions.get()
        now = timezone.now()
        Post.objects.filter(pk=post.pk).update(starts_at=now - timedelta(minutes=5), ends_at=now + timedelta(minutes=55))
        for who in (a, b):
            self.client.force_authenticate(who)
            self.client.post(f'/api/sessions/{group.pk}/confirm/')
        group.refresh_from_db()
        self.assertEqual(group.status, 'SCHEDULED')


class CancellationAfterClosureTests(LifecycleBase):
    def cancel(self, user):
        self.client.force_authenticate(user)
        return self.client.post(f'/api/sessions/{self.session.pk}/cancel/')

    def test_completed_session_cannot_be_cancelled(self):
        testing.move_to_past(self.session)
        r = self.cancel(self.learner)
        self.assertEqual((r.status_code, r.data['code']), (400, 'STATE'))
        self.assertEqual(self.reload().status, 'COMPLETED')

    def test_cancelling_twice_is_harmless(self):
        self.assertEqual(self.cancel(self.learner).status_code, 204)
        self.assertEqual(self.cancel(self.tutor).status_code, 204)
        self.assertEqual(self.reload().status, 'CANCELLED')

    def test_scheduled_session_can_still_be_cancelled(self):
        self.assertEqual(self.cancel(self.tutor).status_code, 204)
        self.assertEqual(self.reload().status, 'CANCELLED')

    def test_withdrawing_the_post_after_the_class_is_refused_and_keeps_it_completed(self):
        testing.move_to_past(self.session)
        lifecycle.complete_due_sessions()
        with self.assertRaises(DomainError):
            services.cancel_post(self.tutor, self.session.post_id)
        self.assertEqual(self.reload().status, 'COMPLETED')

    def test_withdrawing_the_post_cancels_scheduled_sessions(self):
        services.cancel_post(self.tutor, self.session.post_id)
        self.assertEqual(self.reload().status, 'CANCELLED')
