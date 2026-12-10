"""Reprogramación con acuerdo de ambas partes.

Corre con: python manage.py test tutoring
"""
from datetime import timedelta

from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APITestCase

from config import testing
from tutoring import services
from tutoring.models import Post, RescheduleProposal


class RescheduleTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.tutor = testing.tutor('tutor@unal.edu.co', name='Tutora Uno')
        self.learner = testing.account('aprendiz@unal.edu.co', 'Aprendiz Uno')
        self.session = testing.scheduled_session(self.tutor, self.learner, days=3, hour=10)
        self.new_start = testing.in_days(5, 15)
        self.new_end = self.new_start + timedelta(hours=1)

    def propose(self, user, start=None, end=None, session=None):
        self.client.force_authenticate(user)
        return self.client.post(f'/api/sessions/{(session or self.session).pk}/reschedule/', {
            'starts_at': (start or self.new_start).isoformat(), 'ends_at': (end or self.new_end).isoformat()}, format='json')

    def answer(self, user, proposal_id, action):
        self.client.force_authenticate(user)
        return self.client.post(f'/api/reschedules/{proposal_id}/{action}/')

    def post(self):
        return Post.objects.get(pk=self.session.post_id)

    def test_nothing_changes_until_the_other_side_accepts(self):
        before = self.post().starts_at
        r = self.propose(self.learner)
        self.assertEqual(r.status_code, 201)
        self.assertTrue(r.data['mine'])
        self.assertEqual(self.post().starts_at, before)

    def test_acceptance_moves_the_session_for_both(self):
        pid = self.propose(self.learner).data['id']
        self.assertEqual(self.answer(self.tutor, pid, 'accept').status_code, 204)
        post = self.post()
        self.assertEqual((post.starts_at, post.ends_at), (self.new_start, self.new_end))
        for who in (self.learner, self.tutor):
            self.client.force_authenticate(who)
            row = self.client.get('/api/sessions/mine/').data[0]
            self.assertEqual(row['post']['starts_at'], self.new_start.astimezone(timezone.get_current_timezone()).isoformat())
            self.assertIsNone(row['pending_reschedule'])
        self.assertEqual(RescheduleProposal.objects.get().status, 'ACCEPTED')

    def test_tutor_can_propose_and_learner_accepts(self):
        pid = self.propose(self.tutor).data['id']
        self.assertEqual(self.answer(self.learner, pid, 'accept').status_code, 204)
        self.assertEqual(self.post().starts_at, self.new_start)

    def test_rejection_keeps_the_original_time(self):
        before = self.post().starts_at
        pid = self.propose(self.learner).data['id']
        self.answer(self.tutor, pid, 'reject')
        self.assertEqual(self.post().starts_at, before)
        self.assertEqual(RescheduleProposal.objects.get().status, 'REJECTED')

    def test_proposer_cannot_accept_their_own_proposal(self):
        pid = self.propose(self.learner).data['id']
        r = self.answer(self.learner, pid, 'accept')
        self.assertEqual((r.status_code, r.data['code']), (400, 'OWN_PROPOSAL'))
        self.assertEqual(RescheduleProposal.objects.get().status, 'PENDING')

    def test_outsider_cannot_answer_or_propose(self):
        pid = self.propose(self.learner).data['id']
        outsider = testing.account('intruso@unal.edu.co')
        self.assertEqual(self.answer(outsider, pid, 'accept').status_code, 403)
        self.assertEqual(self.propose(outsider).status_code, 403)

    def test_only_one_pending_proposal_at_a_time(self):
        self.propose(self.learner)
        r = self.propose(self.tutor, start=self.new_start + timedelta(days=1), end=self.new_end + timedelta(days=1))
        self.assertEqual((r.status_code, r.data['code']), (409, 'PENDING_PROPOSAL'))

    def test_proposer_can_withdraw_and_then_propose_again(self):
        pid = self.propose(self.learner).data['id']
        self.assertEqual(self.answer(self.tutor, pid, 'withdraw').status_code, 403)
        self.assertEqual(self.answer(self.learner, pid, 'withdraw').status_code, 204)
        self.assertEqual(self.answer(self.tutor, pid, 'accept').data['code'], 'STATE')
        self.assertEqual(self.propose(self.tutor).status_code, 201)

    def test_answered_proposal_cannot_be_answered_again(self):
        pid = self.propose(self.learner).data['id']
        self.answer(self.tutor, pid, 'reject')
        self.assertEqual(self.answer(self.tutor, pid, 'accept').data['code'], 'STATE')

    def test_invalid_times_are_refused(self):
        past = timezone.now() - timedelta(days=1)
        self.assertEqual(self.propose(self.learner, start=past, end=past + timedelta(hours=1)).data['code'], 'INVALID')
        self.assertEqual(self.propose(self.learner, start=self.new_start, end=self.new_start).status_code, 400)
        self.client.force_authenticate(self.learner)
        self.assertEqual(self.client.post(f'/api/sessions/{self.session.pk}/reschedule/', {}, format='json').status_code, 400)

    def test_proposer_must_be_free_at_the_new_time(self):
        other = testing.tutor('otro@unal.edu.co')
        busy = testing.offer(other, days=5, hour=15)
        services.respond(self.learner, busy.pk, '')
        r = self.propose(self.learner)
        self.assertEqual((r.status_code, r.data['code']), (409, 'SCHEDULE_CONFLICT'))

    def test_accepting_rechecks_that_both_are_still_free(self):
        pid = self.propose(self.learner).data['id']
        # Después de recibir la propuesta, la tutora toma una clase de otro tutor en ese mismo horario.
        busy = testing.offer(testing.tutor('otro@unal.edu.co'), days=5, hour=15)
        services.respond(self.tutor, busy.pk, '')
        r = self.answer(self.tutor, pid, 'accept')
        self.assertEqual((r.status_code, r.data['code']), (409, 'SCHEDULE_CONFLICT'))
        self.assertEqual(self.post().starts_at, testing.in_days(3, 10))
        self.assertEqual(RescheduleProposal.objects.get().status, 'PENDING')

    def test_group_classes_cannot_be_rescheduled(self):
        post = testing.offer(self.tutor, days=8, capacity=3)
        services.respond(self.learner, post.pk, '')
        r = self.propose(self.learner, session=post.sessions.get(), start=testing.in_days(9), end=testing.in_days(9, 11))
        self.assertEqual((r.status_code, r.data['code']), (400, 'GROUP_SESSION'))

    def test_session_that_already_started_cannot_be_rescheduled(self):
        Post.objects.filter(pk=self.session.post_id).update(starts_at=timezone.now() - timedelta(minutes=5),
                                                            ends_at=timezone.now() + timedelta(minutes=55))
        self.assertEqual(self.propose(self.learner).data['code'], 'STATE')

    def test_finished_session_cannot_be_rescheduled(self):
        testing.move_to_past(self.session)
        self.assertEqual(self.propose(self.learner).data['code'], 'STATE')

    def test_cancelled_session_cannot_be_rescheduled(self):
        services.cancel_session(self.tutor, self.session.pk)
        self.assertEqual(self.propose(self.learner).data['code'], 'STATE')

    def test_pending_proposal_is_shown_in_the_agenda_and_in_its_own_endpoint(self):
        pid = self.propose(self.learner).data['id']
        self.client.force_authenticate(self.tutor)
        row = self.client.get('/api/sessions/mine/').data[0]
        self.assertEqual(row['pending_reschedule']['id'], pid)
        self.assertFalse(row['pending_reschedule']['mine'])
        self.assertEqual(self.client.get(f'/api/sessions/{self.session.pk}/reschedule/').data['id'], pid)
        self.client.force_authenticate(testing.account('intruso@unal.edu.co'))
        self.assertEqual(self.client.get(f'/api/sessions/{self.session.pk}/reschedule/').status_code, 404)

    def test_no_pending_proposal_returns_null(self):
        self.client.force_authenticate(self.learner)
        r = self.client.get(f'/api/sessions/{self.session.pk}/reschedule/')
        self.assertEqual((r.status_code, r.data), (200, None))

    def test_moved_session_appears_on_the_public_board_at_the_new_time(self):
        offer = Post.objects.get(pk=self.session.post_id)
        Post.objects.filter(pk=offer.pk).update(status='OPEN', capacity=1)  # visible en la cartelera para comprobar el caché
        self.client.force_authenticate(None)
        self.client.get('/api/posts/')
        pid = self.propose(self.learner).data['id']
        self.answer(self.tutor, pid, 'accept')
        self.client.force_authenticate(None)
        row = [p for p in self.client.get('/api/posts/').data if p['id'] == str(offer.pk)][0]
        self.assertEqual(row['starts_at'], self.new_start.astimezone(timezone.get_current_timezone()).isoformat())
