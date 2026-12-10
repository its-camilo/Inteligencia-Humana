"""Reservas de cupo mientras se paga: el cupo se aparta, cuenta para la capacidad y vence a los 30 min.

Aquí se prueban las reglas de tutoring. El cobro y la confirmación con Wompi están en
payments/test_reservations.py. Sin llaves de Wompi, una tutoría con precio no se puede confirmar.
"""
from datetime import timedelta
from unittest import mock

from django.core.cache import cache
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from config import testing
from config.errors import DomainError
from payments.tests import KEYS
from tutoring import services
from tutoring.models import Post, PostResponse, SessionParticipant, TutoringSession, WaitlistEntry
from tutoring.scheduling import join_waitlist, promote_waitlist


def expire(response: PostResponse) -> None:
    PostResponse.objects.filter(pk=response.pk).update(payment_due_at=timezone.now() - timedelta(minutes=1))


class ReservationBase(APITestCase):
    def setUp(self):
        cache.clear()
        self.tutor = testing.tutor('tutora@unal.edu.co', name='Tutora Uno')
        self.tutor2 = testing.tutor('tutor2@unal.edu.co', name='Tutor Dos')
        self.learner = testing.account('aprendiz@unal.edu.co', 'Aprendiz Uno')
        self.other = testing.account('otro@unal.edu.co', 'Otro Aprendiz')

    def reserve(self, learner, post):
        return services.respond(learner, post.pk, '')


@override_settings(WOMPI_ENV='sandbox', WOMPI_PUBLIC_KEY='', WOMPI_PRIVATE_KEY='', WOMPI_EVENTS_SECRET='',
                   WOMPI_INTEGRITY_SECRET='')
class WithoutWompiTests(ReservationBase):
    def test_paid_offer_cannot_confirm_a_seat_without_payments(self):
        post = testing.offer(self.tutor, price=20000)
        with self.assertRaises(DomainError) as cm:
            services.respond(self.learner, post.pk, '')
        self.assertEqual((cm.exception.code, cm.exception.http_status), ('PAYMENTS_DISABLED', 503))
        self.assertFalse(PostResponse.objects.exists())
        self.assertFalse(TutoringSession.objects.exists())

    def test_paid_offer_over_the_api_answers_503_and_schedules_nothing(self):
        post = testing.offer(self.tutor, price=20000)
        self.client.force_authenticate(self.learner)
        r = self.client.post(f'/api/posts/{post.pk}/responses/', {'message': ''}, format='json')
        self.assertEqual(r.status_code, 503)
        self.assertEqual(r.data['code'], 'PAYMENTS_DISABLED')
        self.assertFalse(TutoringSession.objects.exists())

    def test_free_offer_is_confirmed_at_once(self):
        post = testing.offer(self.tutor, price=0)
        response = self.reserve(self.learner, post)
        self.assertEqual(response.status, PostResponse.Status.ACCEPTED)
        self.assertEqual(post.sessions.get().participants.count(), 2)

    def test_sync_command_still_frees_expired_reservations_without_wompi(self):
        from django.core.management import call_command
        with override_settings(**KEYS):
            post = testing.offer(self.tutor, price=20000)
            response = self.reserve(self.learner, post)
        expire(response)
        call_command('sync_pending_payments', verbosity=0)
        response.refresh_from_db()
        self.assertEqual(response.status, PostResponse.Status.RELEASED)


@override_settings(**KEYS)
class ReservationTests(ReservationBase):
    def test_taking_a_paid_seat_reserves_it_and_schedules_nothing(self):
        post = testing.offer(self.tutor, price=20000)
        response = self.reserve(self.learner, post)
        self.assertEqual(response.status, PostResponse.Status.AWAITING_PAYMENT)
        due = response.payment_due_at - timezone.now()
        self.assertTrue(timedelta(minutes=29) < due <= timedelta(minutes=30))
        post.refresh_from_db()
        self.assertEqual(post.status, Post.Status.OPEN)
        self.assertFalse(TutoringSession.objects.exists())
        self.assertFalse(SessionParticipant.objects.exists())

    def test_reservation_is_capped_at_the_start_of_the_class(self):
        post = testing.offer(self.tutor, price=20000)
        soon = timezone.now() + timedelta(minutes=10)  # la clase empieza antes de que venza el plazo
        Post.objects.filter(pk=post.pk).update(starts_at=soon, ends_at=soon + timedelta(hours=1))
        response = self.reserve(self.learner, post)
        self.assertLessEqual(response.payment_due_at, soon)

    def test_a_live_reservation_fills_the_only_seat(self):
        post = testing.offer(self.tutor, capacity=1, price=20000)
        self.reserve(self.learner, post)
        with self.assertRaises(DomainError) as cm:
            self.reserve(self.other, post)
        self.assertEqual(cm.exception.code, 'FULL')

    def test_reservations_count_against_capacity_in_the_api(self):
        post = testing.offer(self.tutor, capacity=2, price=20000)
        self.reserve(self.learner, post)
        self.reserve(self.other, post)
        third = testing.account('tercera@unal.edu.co')
        self.client.force_authenticate(third)
        r = self.client.post(f'/api/posts/{post.pk}/responses/', {'message': ''}, format='json')
        self.assertEqual(r.status_code, 409)

    def test_a_reservation_blocks_an_overlapping_class_for_the_same_learner(self):
        first = testing.offer(self.tutor, price=20000)
        overlapping = testing.offer(self.tutor2, price=20000)  # mismo horario, otro tutor
        self.reserve(self.learner, first)
        with self.assertRaises(DomainError) as cm:
            self.reserve(self.learner, overlapping)
        self.assertEqual(cm.exception.code, 'SCHEDULE_CONFLICT')

    def test_expired_reservation_frees_the_seat_and_can_be_retried(self):
        post = testing.offer(self.tutor, capacity=1, price=20000)
        first = self.reserve(self.learner, post)
        expire(first)
        self.assertEqual(services.release_expired_reservations(), 1)
        first.refresh_from_db()
        self.assertEqual(first.status, PostResponse.Status.RELEASED)
        self.assertEqual(self.reserve(self.other, post).status, PostResponse.Status.AWAITING_PAYMENT)
        # La misma persona puede volver a intentarlo si todavía hay cupo (después de que el otro venza).
        expire(PostResponse.objects.get(responder=self.other))
        self.assertEqual(self.reserve(self.learner, post).status, PostResponse.Status.AWAITING_PAYMENT)

    def test_release_is_idempotent(self):
        post = testing.offer(self.tutor, price=20000)
        expire(self.reserve(self.learner, post))
        self.assertEqual(services.release_expired_reservations(), 1)
        self.assertEqual(services.release_expired_reservations(), 0)

    def test_cancelling_the_class_releases_its_reservations(self):
        post = testing.offer(self.tutor, price=20000)
        response = self.reserve(self.learner, post)
        services.cancel_post(self.tutor, post.pk)
        response.refresh_from_db()
        self.assertEqual(response.status, PostResponse.Status.RELEASED)
        self.assertIsNone(response.payment_due_at)

    def test_open_request_choice_waits_for_payment_and_keeps_the_others_pending(self):
        start = testing.in_days(3, 10)
        request = services.create_post(self.learner, {
            'type': Post.Type.REQUEST, 'subject': testing.subject(), 'title': 'Integrales', 'description': '',
            'modality': 'VIRTUAL', 'place': '', 'price': 20000, 'capacity': 1,
            'starts_at': start, 'ends_at': start + timedelta(hours=1)})
        mine = services.respond(self.tutor, request.pk, 'Puedo explicar integrales por partes con ejemplos.')
        other = services.respond(self.tutor2, request.pk, 'Tengo ejercicios resueltos de integrales por partes.')
        chosen = services.accept(self.learner, mine.pk)
        self.assertEqual(chosen.status, PostResponse.Status.AWAITING_PAYMENT)
        other.refresh_from_db()
        self.assertEqual(other.status, PostResponse.Status.PENDING)
        self.assertFalse(TutoringSession.objects.exists())
        with self.assertRaises(DomainError):  # no se puede elegir a otra persona mientras se paga
            services.accept(self.learner, other.pk)
        # Si no paga, vuelve a estar pendiente y se puede elegir de nuevo.
        expire(chosen)
        services.release_expired_reservations()
        chosen.refresh_from_db()
        self.assertEqual(chosen.status, PostResponse.Status.PENDING)
        self.assertEqual(services.accept(self.learner, other.pk).status, PostResponse.Status.AWAITING_PAYMENT)

    def test_direct_request_acceptance_waits_for_payment_and_leaves_the_tutor_inbox(self):
        start = testing.in_days(3, 10)
        tutor = testing.tutor('directa@unal.edu.co', slots=[(start - timedelta(hours=2), start + timedelta(hours=3))])
        post = services.create_direct_request(self.learner, tutor, {
            'subject': testing.subject(), 'title': 'Límites', 'description': '', 'modality': 'VIRTUAL', 'place': '',
            'price': 15000, 'starts_at': start, 'ends_at': start + timedelta(hours=1)})
        response = services.answer_direct_request(tutor, post.pk, True)
        self.assertEqual(response.status, PostResponse.Status.AWAITING_PAYMENT)
        self.assertFalse(TutoringSession.objects.exists())
        self.client.force_authenticate(tutor)
        self.assertEqual(self.client.get('/api/requests/incoming/').data, [])
        expire(response)
        services.release_expired_reservations()
        response.refresh_from_db()
        self.assertEqual(response.status, PostResponse.Status.RELEASED)
        self.assertEqual(len(self.client.get('/api/requests/incoming/').data), 1)

    def test_a_waiting_person_gets_the_seat_when_a_reservation_expires(self):
        post = testing.offer(self.tutor, capacity=1, price=20000)
        first = self.reserve(self.learner, post)
        waiting = join_waitlist(self.other, post.pk)  # hay cupo reservado: sí se puede entrar a la fila
        self.assertEqual(waiting.status, WaitlistEntry.Status.WAITING)
        expire(first)
        services.release_expired_reservations()
        waiting.refresh_from_db()
        self.assertEqual(waiting.status, WaitlistEntry.Status.PROMOTED)
        self.assertEqual(PostResponse.objects.get(responder=self.other).status, PostResponse.Status.AWAITING_PAYMENT)
        self.assertFalse(TutoringSession.objects.exists())
        first.refresh_from_db()
        self.assertEqual(first.status, PostResponse.Status.RELEASED)

    def test_waitlist_promotion_does_not_notify_before_payment(self):
        post = testing.offer(self.tutor, capacity=1, price=20000)
        self.reserve(self.learner, post)
        join_waitlist(self.other, post.pk)
        with mock.patch('tutoring.signals.waitlist_promoted.send') as sent:
            expire(PostResponse.objects.get(responder=self.learner))
            services.release_expired_reservations()
        sent.assert_not_called()

    def test_free_offers_are_not_affected_by_reservations(self):
        post = testing.offer(self.tutor, capacity=1, price=0)
        self.assertEqual(self.reserve(self.learner, post).status, PostResponse.Status.ACCEPTED)
        self.assertEqual(services.seats_taken(post), 1)

    def test_seed_mode_schedules_a_paid_offer_without_charging(self):
        post = testing.offer(self.tutor, price=20000)
        response = services.respond(self.learner, post.pk, '', charge=False)
        self.assertEqual(response.status, PostResponse.Status.ACCEPTED)
        self.assertEqual(post.sessions.get().participants.count(), 2)
