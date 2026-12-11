"""Entregar un cupo pagado y pagos que llegan tarde: quedan por reembolsar y nunca se devuelven solos.

Corre con: python manage.py test payments.test_give_up_seat
"""
from unittest import mock

from django.test import override_settings

from config import testing
from payments.models import Payment
from payments.tests import KEYS, PaymentBase
from tutoring.models import Post, PostResponse, TutoringSession


@override_settings(**KEYS)
class GiveUpPaidSeatTests(PaymentBase):
    def setUp(self):
        super().setUp()  # tutor y aprendiz de prueba, y Wompi simulado sin red
        self.post = testing.offer(self.tutor, days=6, capacity=2, price=20000)  # otro día: la base ya agenda a las 10 del día 3

    def pay_for(self, user):
        """Paga el cupo de la clase y deja que Wompi lo apruebe (el webhook confirma el cupo)."""
        self.client.force_authenticate(user)
        self.client.post('/api/payments/checkout/', {'post_id': self.post.pk}, format='json')
        payment = Payment.objects.filter(post=self.post, payer=user).latest('id')
        self.webhook(self.event(payment))
        return Payment.objects.get(pk=payment.pk)

    def leave(self, user):
        self.client.force_authenticate(user)
        return self.client.post(f'/api/posts/{self.post.pk}/leave/')

    def test_giving_up_a_paid_seat_leaves_the_refund_for_the_admin_and_calls_no_wompi(self):
        payment = self.pay_for(self.learner)
        self.assertEqual(payment.refund_status, 'NONE')
        with mock.patch('payments.wompi.requests.post') as refund:
            self.assertEqual(self.leave(self.learner).status_code, 204)
        refund.assert_not_called()
        payment.refresh_from_db()
        self.assertEqual((payment.status, payment.refund_status), ('APPROVED', 'PENDING'))
        self.assertEqual(PostResponse.objects.get(post=self.post, responder=self.learner).status,
                         PostResponse.Status.WITHDRAWN)

    def test_leaving_before_paying_creates_no_refund_and_no_seat(self):
        self.client.force_authenticate(self.learner)
        self.client.post('/api/payments/checkout/', {'post_id': self.post.pk}, format='json')
        self.assertEqual(self.leave(self.learner).data['code'], 'NOT_ENROLLED')
        self.assertFalse(Payment.objects.filter(refund_status='PENDING').exists())

    def test_payment_that_arrives_after_abandoning_confirms_the_seat_while_capacity_is_free(self):
        self.client.force_authenticate(self.learner)
        self.client.post('/api/payments/checkout/', {'post_id': self.post.pk}, format='json')
        payment = Payment.objects.get(post=self.post, payer=self.learner)
        self.webhook(self.event(payment))  # abandonó Wompi, pero el pago llegó después: hay cupo
        payment.refresh_from_db()
        self.assertEqual((payment.refund_status, payment.session is not None), ('NONE', True))
        self.assertEqual(PostResponse.objects.get(post=self.post, responder=self.learner).status,
                         PostResponse.Status.ACCEPTED)

    def test_legacy_accepted_seat_with_a_payment_and_no_session_is_left_for_the_admin(self):
        response = PostResponse.objects.create(post=self.post, responder=self.learner,
                                               status=PostResponse.Status.ACCEPTED)
        payment = Payment.objects.create(response=response, post=self.post, payer=self.learner,
                                         reference='LEGACY-1', amount_in_cents=2000000,
                                         status=Payment.Status.APPROVED, refund_status=Payment.Refund.NONE)
        self.assertEqual(self.leave(self.learner).status_code, 204)
        payment.refresh_from_db()
        self.assertEqual(payment.refund_status, 'PENDING')
