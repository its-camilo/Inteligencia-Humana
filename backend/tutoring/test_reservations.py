"""Cupos con precio en la capa de tutoría: no se aparta nada; solo `confirm_paid_seat` confirma.

El cobro completo (Wompi, webhook, reembolsos) está en payments/test_reservations.py.
"""
from django.core.cache import cache
from django.test import TestCase

from config import testing
from config.errors import DomainError
from tutoring import services
from tutoring.models import PostResponse, TutoringSession, WaitlistEntry
from tutoring.scheduling import join_waitlist, leave_offer


class PricedSeatRulesTests(TestCase):
    def setUp(self):
        cache.clear()
        self.tutor = testing.tutor('tutor@unal.edu.co', name='Tutora Uno')
        self.learner = testing.account('aprendiz@unal.edu.co', 'Aprendiz Uno')
        self.other = testing.account('otro@unal.edu.co', 'Otro Aprendiz')
        self.post = testing.offer(self.tutor, capacity=1, price=20000)

    def test_taking_a_priced_seat_without_payment_is_refused_and_creates_nothing(self):
        with self.assertRaises(DomainError) as ctx:
            services.respond(self.learner, self.post.pk, '')
        self.assertEqual(ctx.exception.code, 'PAYMENT_REQUIRED')
        self.assertFalse(PostResponse.objects.exists())
        self.assertFalse(TutoringSession.objects.exists())

    def test_a_pending_checkout_does_not_occupy_the_seat(self):
        self.assertIsNone(services.seat_blocker(self.post, self.learner))  # aviso previo, sin reservar
        self.assertEqual(services.seats_taken(self.post), 0)
        self.assertIsNone(services.seat_blocker(self.post, self.other))

    def test_approval_confirms_the_seat_when_capacity_is_still_free(self):
        response, session = services.confirm_paid_seat(self.post.pk, self.learner.pk)
        response.refresh_from_db()
        self.assertEqual(response.status, PostResponse.Status.ACCEPTED)
        self.assertEqual(session.status, TutoringSession.Status.SCHEDULED)
        self.assertEqual(services.seats_taken(self.post), 1)

    def test_approval_without_capacity_confirms_nothing(self):
        services.confirm_paid_seat(self.post.pk, self.learner.pk)
        self.assertIsNone(services.confirm_paid_seat(self.post.pk, self.other.pk))
        self.assertFalse(PostResponse.objects.filter(responder=self.other).exists())
        self.assertEqual(services.seats_taken(self.post), 1)

    def test_approval_of_the_same_learner_twice_confirms_one_seat(self):
        services.confirm_paid_seat(self.post.pk, self.learner.pk)
        self.assertIsNone(services.confirm_paid_seat(self.post.pk, self.learner.pk))
        self.assertEqual(PostResponse.objects.filter(responder=self.learner).count(), 1)

    def test_waitlist_is_not_promoted_for_priced_offers_because_no_seat_is_held(self):
        services.confirm_paid_seat(self.post.pk, self.learner.pk)
        join_waitlist(self.other, self.post.pk)
        leave_offer(self.learner, self.post.pk)
        self.assertEqual(WaitlistEntry.objects.get(account=self.other).status, WaitlistEntry.Status.WAITING)
        self.assertEqual(services.seats_taken(self.post), 0)

    def test_free_offers_still_promote_the_waitlist(self):
        free = testing.offer(self.tutor, days=5, capacity=1, price=0)
        services.respond(self.learner, free.pk, '')
        join_waitlist(self.other, free.pk)
        leave_offer(self.learner, free.pk)
        self.assertEqual(WaitlistEntry.objects.get(account=self.other).status, WaitlistEntry.Status.PROMOTED)

    def test_seed_mode_schedules_a_paid_offer_without_charging(self):
        response = services.respond(self.learner, self.post.pk, '', charge=False)
        self.assertEqual(response.status, PostResponse.Status.ACCEPTED)
        self.assertEqual(TutoringSession.objects.get(post=self.post).status, TutoringSession.Status.SCHEDULED)
