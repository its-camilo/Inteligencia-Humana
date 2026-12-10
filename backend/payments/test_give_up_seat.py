"""Entregar un cupo pagado y pagos que llegan tarde: quedan por reembolsar y nunca se devuelven solos.

Corre con: python manage.py test payments.test_give_up_seat
"""
from unittest import mock

from django.test import override_settings

from config import testing
from payments.models import Payment
from payments.tests import KEYS, PaymentBase
from tutoring import services as tutoring_services
from tutoring.models import Post, PostResponse, TutoringSession


@override_settings(**KEYS)
class GiveUpPaidSeatTests(PaymentBase):
    def setUp(self):
        super().setUp()  # tutor y aprendiz de prueba, y Wompi simulado sin red
        self.post = testing.offer(self.tutor, days=6, capacity=2, price=20000)  # otro día: la base ya agenda a las 10 del día 3

    def pay_for(self, response):
        self.client.force_authenticate(response.responder)
        self.client.post('/api/payments/checkout/', {'response_id': response.pk}, format='json')
        payment = Payment.objects.filter(response=response).latest('id')
        self.webhook(self.event(payment))
        return Payment.objects.get(pk=payment.pk)

    def leave(self, user):
        self.client.force_authenticate(user)
        return self.client.post(f'/api/posts/{self.post.pk}/leave/')

    def test_giving_up_a_paid_seat_leaves_the_refund_for_the_admin_and_calls_no_wompi(self):
        response = tutoring_services.respond(self.learner, self.post.pk, '')
        payment = self.pay_for(response)
        self.assertEqual(payment.refund_status, 'NONE')
        with mock.patch('payments.wompi.requests.post') as refund:
            self.assertEqual(self.leave(self.learner).status_code, 204)
        refund.assert_not_called()
        payment.refresh_from_db()
        self.assertEqual((payment.status, payment.refund_status), ('APPROVED', 'PENDING'))
        self.assertEqual(PostResponse.objects.get(pk=response.pk).status, PostResponse.Status.WITHDRAWN)

    def test_releasing_an_unpaid_reservation_creates_no_refund(self):
        tutoring_services.respond(self.learner, self.post.pk, '')
        self.assertEqual(self.leave(self.learner).status_code, 204)
        self.assertFalse(Payment.objects.filter(refund_status='PENDING').exists())

    def test_payment_that_arrives_after_releasing_the_reservation_does_not_confirm_the_seat(self):
        response = tutoring_services.respond(self.learner, self.post.pk, '')
        self.client.force_authenticate(self.learner)
        self.client.post('/api/payments/checkout/', {'response_id': response.pk}, format='json')
        payment = Payment.objects.get(response=response)
        self.assertEqual(self.leave(self.learner).status_code, 204)  # la persona cambió de idea antes de pagar
        with mock.patch('payments.wompi.requests.post') as refund, self.captureOnCommitCallbacks(execute=True):
            self.webhook(self.event(payment))
        refund.assert_not_called()
        payment.refresh_from_db()
        response.refresh_from_db()
        self.assertEqual((payment.status, payment.refund_status), ('APPROVED', 'PENDING'))
        self.assertEqual(response.status, PostResponse.Status.WITHDRAWN)  # no volvió a quedar agendado
        self.assertFalse(TutoringSession.objects.filter(post=self.post).exists())
        self.post.refresh_from_db()
        self.assertEqual(self.post.status, Post.Status.OPEN)

    def test_legacy_accepted_seat_with_a_payment_and_no_session_is_left_for_the_admin(self):
        response = tutoring_services.respond(self.learner, self.post.pk, '')
        payment = Payment.objects.create(response=response, payer=self.learner, reference='LEGACY-1',
                                         amount_in_cents=2000000, status=Payment.Status.APPROVED,
                                         refund_status=Payment.Refund.NONE)
        PostResponse.objects.filter(pk=response.pk).update(status=PostResponse.Status.ACCEPTED)
        self.assertEqual(self.leave(self.learner).status_code, 204)
        payment.refresh_from_db()
        self.assertEqual(payment.refund_status, 'PENDING')
