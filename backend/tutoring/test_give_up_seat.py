"""Entregar un cupo de una oferta aunque los datos estén a medias, y liberar una reserva que no se pagó.

Reproduce el reporte de Camilo: la postulación aparecía como aceptada, pero la API respondía
NOT_ENROLLED porque la tutoría estaba cancelada, el participante no existía o la tutoría no existía.
Corre con: python manage.py test tutoring.test_give_up_seat
"""
from datetime import timedelta
from unittest import mock

from django.core.cache import cache
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from config import testing
from payments.tests import KEYS, wompi_data
from tutoring import services
from tutoring.models import Post, PostResponse, SessionParticipant, TutoringSession, WaitlistEntry


class GiveUpBase(APITestCase):
    def setUp(self):
        cache.clear()
        self.tutor = testing.tutor('tutor@unal.edu.co', name='Tutora Uno')
        self.a = testing.account('a@unal.edu.co', 'Ana')
        self.b = testing.account('b@unal.edu.co', 'Beto')
        self.c = testing.account('c@unal.edu.co', 'Cata')
        self.post = testing.offer(self.tutor, days=4, capacity=2)
        services.respond(self.a, self.post.pk, '', charge=False)
        services.respond(self.b, self.post.pk, '', charge=False)
        self.session = self.post.sessions.get()

    def leave(self, user, post=None):
        self.client.force_authenticate(user)
        return self.client.post(f'/api/posts/{(post or self.post).pk}/leave/')

    def response_of(self, user, post=None):
        return PostResponse.objects.filter(post=post or self.post, responder=user).latest('id')

    def join_waitlist_as_c(self):
        self.client.force_authenticate(self.c)
        r = self.client.post(f'/api/posts/{self.post.pk}/waitlist/')
        self.assertEqual(r.status_code, 201)


class LegacyAcceptedSeatTests(GiveUpBase):
    """Postulación ACCEPTED con la tutoría en un estado que ya no cuadra."""

    def test_accepted_without_participant_is_released_and_next_in_line_gets_the_seat(self):
        self.join_waitlist_as_c()
        SessionParticipant.objects.filter(session=self.session, account=self.a).delete()  # participante ausente
        r = self.leave(self.a)
        self.assertEqual(r.status_code, 204)
        self.assertEqual(self.response_of(self.a).status, PostResponse.Status.WITHDRAWN)
        self.assertEqual(self.response_of(self.c).status, PostResponse.Status.ACCEPTED)
        self.assertEqual(WaitlistEntry.objects.get(account=self.c).status, WaitlistEntry.Status.PROMOTED)

    def test_accepted_in_a_cancelled_session_is_released_without_not_enrolled(self):
        self.join_waitlist_as_c()
        TutoringSession.objects.filter(pk=self.session.pk).update(status=TutoringSession.Status.CANCELLED)
        r = self.leave(self.a)
        self.assertEqual(r.status_code, 204)
        self.assertEqual(self.response_of(self.a).status, PostResponse.Status.WITHDRAWN)
        self.assertEqual(WaitlistEntry.objects.get(account=self.c).status, WaitlistEntry.Status.PROMOTED)

    def test_accepted_with_no_session_at_all_is_released(self):
        TutoringSession.objects.filter(pk=self.session.pk).delete()
        r = self.leave(self.a)
        self.assertEqual(r.status_code, 204)
        self.assertEqual(self.response_of(self.a).status, PostResponse.Status.WITHDRAWN)

    def test_the_post_reopens_when_a_full_class_loses_a_seat_on_legacy_data(self):
        Post.objects.filter(pk=self.post.pk).update(status=Post.Status.FULL)
        SessionParticipant.objects.filter(session=self.session, account=self.a).delete()
        self.assertEqual(self.leave(self.a).status_code, 204)
        self.post.refresh_from_db()
        self.assertEqual(self.post.status, Post.Status.OPEN)

    def test_the_accepted_response_is_the_source_of_truth_for_the_refusal(self):
        """Una postulación ACCEPTED aunque no haya tutoría sigue siendo un cupo: no es NOT_ENROLLED."""
        TutoringSession.objects.filter(pk=self.session.pk).delete()
        self.assertEqual(self.leave(self.a).status_code, 204)

    def test_someone_with_no_seat_at_all_still_gets_not_enrolled(self):
        r = self.leave(self.c)
        self.assertEqual((r.status_code, r.data['code']), (400, 'NOT_ENROLLED'))

    def test_giving_up_twice_is_refused_as_not_enrolled(self):
        self.assertEqual(self.leave(self.a).status_code, 204)
        self.assertEqual(self.leave(self.a).data['code'], 'NOT_ENROLLED')

    def test_a_started_class_still_refuses_with_state(self):
        Post.objects.filter(pk=self.post.pk).update(starts_at=timezone.now() - timedelta(minutes=5))
        self.assertEqual(self.leave(self.a).data['code'], 'STATE')


@override_settings(**KEYS)
class ReservationReleaseTests(APITestCase):
    """Una reserva AWAITING_PAYMENT (cupo apartado mientras se paga) se libera desde el mismo endpoint."""

    def setUp(self):
        cache.clear()
        self.wompi_get = mock.patch('payments.wompi.requests.get', return_value=wompi_data([])).start()
        self.addCleanup(mock.patch.stopall)
        self.tutor = testing.tutor('tutora@unal.edu.co', name='Tutora Uno')
        self.learner = testing.account('aprendiz@unal.edu.co', 'Aprendiz Uno')
        self.other = testing.account('otro@unal.edu.co', 'Otro Aprendiz')
        self.post = testing.offer(self.tutor, capacity=1, price=20000)
        self.reservation = services.respond(self.learner, self.post.pk, '')
        self.assertEqual(self.reservation.status, PostResponse.Status.AWAITING_PAYMENT)

    def leave(self, user):
        self.client.force_authenticate(user)
        return self.client.post(f'/api/posts/{self.post.pk}/leave/')

    def test_releasing_a_reservation_frees_the_seat_without_a_session(self):
        self.assertEqual(self.leave(self.learner).status_code, 204)
        self.reservation.refresh_from_db()
        self.assertEqual((self.reservation.status, self.reservation.payment_due_at),
                         (PostResponse.Status.WITHDRAWN, None))
        self.assertFalse(TutoringSession.objects.exists())
        self.post.refresh_from_db()
        self.assertEqual(self.post.status, Post.Status.OPEN)
        self.assertEqual(services.seats_taken(self.post), 0)

    def test_the_freed_seat_can_be_taken_again_right_away(self):
        self.leave(self.learner)
        self.assertEqual(services.respond(self.other, self.post.pk, '').status, PostResponse.Status.AWAITING_PAYMENT)

    def test_the_next_in_line_gets_the_reserved_seat_when_a_reservation_is_released(self):
        third = testing.account('tercera@unal.edu.co', 'Tercera')
        self.client.force_authenticate(third)
        self.assertEqual(self.client.post(f'/api/posts/{self.post.pk}/waitlist/').status_code, 201)
        self.leave(self.learner)
        entry = WaitlistEntry.objects.get(account=third)
        self.assertEqual(entry.status, WaitlistEntry.Status.PROMOTED)
        self.assertEqual(PostResponse.objects.get(responder=third).status, PostResponse.Status.AWAITING_PAYMENT)

    def test_a_reservation_that_was_released_is_not_a_seat_anymore(self):
        self.leave(self.learner)
        self.assertEqual(self.leave(self.learner).data['code'], 'NOT_ENROLLED')
