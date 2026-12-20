"""Lista de espera en ofertas llenas y entrega de cupos.

Corre con: python manage.py test tutoring
"""
from django.core.cache import cache
from rest_framework.test import APITestCase

from config import testing
from tutoring import services
from tutoring.models import Post, PostResponse, SessionParticipant, TutoringSession, WaitlistEntry


class WaitlistTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.tutor = testing.tutor('tutor@unal.edu.co', name='Tutora Uno')
        self.a = testing.account('a@unal.edu.co', 'Ana')
        self.b = testing.account('b@unal.edu.co', 'Beto')
        self.c = testing.account('c@unal.edu.co', 'Cata')
        self.post = testing.offer(self.tutor, days=4, capacity=2)
        services.respond(self.a, self.post.pk, '')
        services.respond(self.b, self.post.pk, '')  # llena la clase
        self.post.refresh_from_db()

    def join(self, user, post=None):
        self.client.force_authenticate(user)
        return self.client.post(f'/api/posts/{(post or self.post).pk}/waitlist/')

    def leave_seat(self, user):
        self.client.force_authenticate(user)
        return self.client.post(f'/api/posts/{self.post.pk}/leave/')

    def seats_taken(self):
        return PostResponse.objects.filter(post=self.post, status='ACCEPTED').count()

    def test_full_offer_accepts_a_waitlist_entry_with_position(self):
        self.assertEqual(self.post.status, Post.Status.FULL)
        r = self.join(self.c)
        self.assertEqual(r.status_code, 201)
        self.assertEqual((r.data['status'], r.data['position']), ('WAITING', 1))

    def test_positions_follow_arrival_order(self):
        d = testing.account('d@unal.edu.co')
        self.join(self.c)
        self.join(d)
        self.client.force_authenticate(d)
        self.assertEqual(self.client.get('/api/waitlist/mine/').data[0]['position'], 2)

    def test_cannot_join_when_there_are_seats_left(self):
        open_offer = testing.offer(self.tutor, days=6, capacity=3)
        r = self.join(self.c, open_offer)
        self.assertEqual((r.status_code, r.data['code']), (400, 'HAS_SEATS'))

    def test_cannot_join_twice_nor_as_author_nor_when_already_enrolled(self):
        self.join(self.c)
        self.assertEqual(self.join(self.c).data['code'], 'DUPLICATE')
        self.assertEqual(self.join(self.tutor).data['code'], 'OWN_POST')
        self.assertEqual(self.join(self.a).data['code'], 'DUPLICATE')

    def test_requests_and_closed_posts_have_no_waitlist(self):
        request = services.create_post(self.c, {
            'type': 'REQUEST', 'subject': testing.subject(), 'title': 'Necesito ayuda', 'description': '',
            'modality': 'VIRTUAL', 'place': '', 'price': 15000, 'capacity': 1,
            'starts_at': testing.in_days(5), 'ends_at': testing.in_days(5, 11)})
        self.assertEqual(self.join(self.a, request).data['code'], 'NOT_OFFER')
        services.cancel_post(self.tutor, self.post.pk)
        self.assertEqual(self.join(self.c).data['code'], 'CLOSED')

    def test_requires_login(self):
        self.client.force_authenticate(None)
        self.assertEqual(self.client.post(f'/api/posts/{self.post.pk}/waitlist/').status_code, 401)
        self.assertEqual(self.client.get('/api/waitlist/mine/').status_code, 401)

    def test_leaving_the_waitlist(self):
        self.join(self.c)
        self.client.force_authenticate(self.c)
        self.assertEqual(self.client.delete(f'/api/posts/{self.post.pk}/waitlist/').status_code, 204)
        self.assertEqual(self.client.get('/api/waitlist/mine/').data, [])
        self.assertEqual(self.client.delete(f'/api/posts/{self.post.pk}/waitlist/').data['code'], 'NOT_WAITING')

    def test_freed_seat_goes_to_the_first_in_line_and_the_class_stays_full(self):
        d = testing.account('d@unal.edu.co')
        self.join(self.c)
        self.join(d)
        self.assertEqual(self.leave_seat(self.a).status_code, 204)
        self.post.refresh_from_db()
        self.assertEqual(self.post.status, Post.Status.FULL)
        self.assertEqual(self.seats_taken(), 2)
        learners = set(SessionParticipant.objects.filter(
            session__post=self.post, role='LEARNER').values_list('account__email', flat=True))
        self.assertEqual(learners, {'b@unal.edu.co', 'c@unal.edu.co'})
        self.client.force_authenticate(self.c)
        mine = self.client.get('/api/waitlist/mine/').data[0]
        self.assertEqual(mine['status'], 'PROMOTED')
        self.assertIsNone(mine['position'])
        self.client.force_authenticate(d)
        self.assertEqual(self.client.get('/api/waitlist/mine/').data[0]['position'], 1)

    def test_promoted_person_sees_the_session_in_their_agenda(self):
        self.join(self.c)
        self.leave_seat(self.a)
        self.client.force_authenticate(self.c)
        rows = self.client.get('/api/sessions/mine/').data
        self.assertEqual([(r['status'], r['my_role']) for r in rows], [('SCHEDULED', 'LEARNER')])

    def test_without_a_waitlist_the_class_reopens(self):
        self.leave_seat(self.a)
        self.post.refresh_from_db()
        self.assertEqual(self.post.status, Post.Status.OPEN)
        self.assertEqual(self.seats_taken(), 1)
        self.client.force_authenticate(None)
        self.assertIn(str(self.post.pk), [p['id'] for p in self.client.get('/api/posts/').data])

    def test_person_with_a_schedule_conflict_is_skipped_and_the_next_gets_the_seat(self):
        d = testing.account('d@unal.edu.co')
        self.join(self.c)
        self.join(d)
        other_tutor = testing.tutor('otro@unal.edu.co')
        busy = testing.offer(other_tutor, days=4, capacity=1)  # mismo horario que la clase llena
        services.respond(self.c, busy.pk, '')
        self.leave_seat(self.a)
        self.assertEqual(WaitlistEntry.objects.get(account=self.c).status, 'SKIPPED')
        self.assertEqual(WaitlistEntry.objects.get(account=d).status, 'PROMOTED')

    def test_only_one_seat_is_given_per_freed_seat(self):
        d = testing.account('d@unal.edu.co')
        self.join(self.c)
        self.join(d)
        self.leave_seat(self.a)
        self.assertEqual(WaitlistEntry.objects.filter(status='WAITING').count(), 1)
        self.assertEqual(self.seats_taken(), 2)

    def test_leaving_without_a_seat_is_refused(self):
        r = self.leave_seat(self.c)
        self.assertEqual((r.status_code, r.data['code']), (400, 'NOT_ENROLLED'))

    def test_leaving_twice_is_refused(self):
        self.leave_seat(self.a)
        self.assertEqual(self.leave_seat(self.a).data['code'], 'NOT_ENROLLED')

    def test_the_last_learner_leaving_cancels_the_empty_session_and_a_new_one_can_start(self):
        solo = testing.offer(self.tutor, days=9, capacity=1)
        services.respond(self.c, solo.pk, '')
        first = solo.sessions.get()
        self.client.force_authenticate(self.c)
        self.client.post(f'/api/posts/{solo.pk}/leave/')
        first.refresh_from_db()
        solo.refresh_from_db()
        self.assertEqual((first.status, solo.status), ('CANCELLED', Post.Status.OPEN))
        services.respond(self.a, solo.pk, '')
        self.assertEqual(solo.sessions.filter(status=TutoringSession.Status.SCHEDULED).count(), 1)

    def test_seat_taken_after_leaving_can_be_retaken(self):
        self.leave_seat(self.a)
        self.client.force_authenticate(self.a)
        r = self.client.post(f'/api/posts/{self.post.pk}/responses/', {'message': ''}, format='json')
        self.assertEqual(r.status_code, 201)

    def test_cannot_leave_a_class_that_already_started(self):
        from django.utils import timezone
        from datetime import timedelta
        Post.objects.filter(pk=self.post.pk).update(starts_at=timezone.now() - timedelta(minutes=5),
                                                    ends_at=timezone.now() + timedelta(minutes=55))
        self.assertEqual(self.leave_seat(self.a).data['code'], 'STATE')
