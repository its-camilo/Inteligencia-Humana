"""Issue #93, punto 4: pago de Wompi que confirma tarde.

Los tres momentos de un cupo con precio:
1. A tiempo: el webhook llega antes del cierre de inscripción (30 min antes del inicio). El cupo se confirma.
2. Tarde, con la inscripción ya cerrada: el webhook llega entre los 30 min previos al inicio y el inicio.
   No se crea cupo. El pago queda por reembolsar a mano y quien pagó recibe aviso.
3. Tarde, con la clase ya empezada o cancelada: igual que el 2.

Las respuestas de Wompi se simulan y ninguna prueba toca la red.
Corre con: DB_ENGINE=sqlite python manage.py test payments.test_late_webhook
"""
from datetime import timedelta
from unittest import mock

from django.utils import timezone

from accounts import services as account_services
from accounts.models import Account
from notifications.models import InAppNotification
from payments.models import Payment
from tutoring import services as tutoring_services
from tutoring.models import Post, PostResponse, TutoringSession

from .test_reservations import SeatPaymentBase

SEAT_REFUND = InAppNotification.Kind.SEAT_REFUND_PENDING


class LateWebhookTests(SeatPaymentBase):
    def pay_at_checkout(self):
        """El aprendiz abre Wompi cuando la clase todavía está abierta."""
        self.assertEqual(self.checkout_offer().status_code, 201)
        return self.only_payment(post=self.post)

    def move_post(self, starts_in: timedelta, hours: float = 1):
        """Pone la publicación a `starts_in` del momento actual (como si el webhook llegara más tarde)."""
        start = timezone.now() + starts_in
        Post.objects.filter(pk=self.post.pk).update(starts_at=start, ends_at=start + timedelta(hours=hours))

    def seat_notices(self):
        return InAppNotification.objects.filter(recipient=self.learner, kind=SEAT_REFUND)

    def assert_no_seat(self, payment):
        payment.refresh_from_db()
        self.assertIsNone(payment.session_id)
        self.assertIsNone(payment.response_id)
        self.assertFalse(PostResponse.objects.filter(responder=self.learner, post=self.post).exists())
        self.assertFalse(TutoringSession.objects.filter(post=self.post, participants__account=self.learner).exists())
        self.assertEqual(payment.status, Payment.Status.APPROVED)
        self.assertEqual(payment.refund_status, Payment.Refund.PENDING)
        self.assertEqual(self.status(), 'REFUND_PENDING')
        self.assertEqual(self.seat_notices().count(), 1)

    def test_1_confirmed_in_time_creates_the_seat_and_no_refund(self):
        payment = self.pay_at_checkout()
        self.assertEqual(self.approve(payment).status_code, 200)
        payment.refresh_from_db()
        self.assertIsNotNone(payment.session_id)
        self.assertEqual(payment.refund_status, Payment.Refund.NONE)
        self.assertEqual(self.status(), 'PAID')
        self.assertFalse(self.seat_notices().exists())

    def test_2_arriving_after_the_enrollment_closed_creates_no_seat_and_marks_a_manual_refund(self):
        payment = self.pay_at_checkout()
        self.move_post(timedelta(minutes=20))  # dentro de los 30 min previos: la inscripción ya cerró
        with mock.patch('payments.wompi.requests.post') as wompi_refund:
            self.assertEqual(self.approve(payment).status_code, 200)
        wompi_refund.assert_not_called()  # la devolución la decide el administrador
        self.assert_no_seat(payment)
        notice = self.seat_notices().get()
        self.assertIn('No se confirmó tu cupo', notice.title)
        self.assertIn('revisará la devolución', notice.body)

    def test_3_arriving_after_the_class_started_creates_no_seat_and_marks_a_manual_refund(self):
        payment = self.pay_at_checkout()
        self.move_post(timedelta(minutes=-5))  # ya empezó
        self.assertEqual(self.approve(payment).status_code, 200)
        self.assert_no_seat(payment)
        self.assertIn('ya no admitía cupos', self.seat_notices().get().body)

    def test_3b_arriving_after_the_class_was_cancelled_is_the_same_as_started(self):
        payment = self.pay_at_checkout()
        tutoring_services.cancel_post(self.tutor, self.post.pk)
        self.assertEqual(self.approve(payment).status_code, 200)
        self.assert_no_seat(payment)

    def test_a_repeated_webhook_does_not_notify_twice(self):
        payment = self.pay_at_checkout()
        self.move_post(timedelta(minutes=20))
        self.approve(payment)
        self.approve(payment)
        self.approve(payment)
        self.assertEqual(self.seat_notices().count(), 1)
        self.assertEqual(Payment.objects.filter(post=self.post).count(), 1)

    def test_the_payer_is_the_only_one_told_and_the_admin_sees_the_refund(self):
        payment = self.pay_at_checkout()
        self.move_post(timedelta(minutes=20))
        self.approve(payment)
        self.assertFalse(InAppNotification.objects.filter(recipient=self.tutor, kind=SEAT_REFUND).exists())
        admin, _ = account_services.create_local_admin('admin', 'una-clave-larga-y-unica-1')
        self.client.force_authenticate(Account.objects.get(pk=admin.pk))
        rows = self.client.get('/api/admin/payments/refunds/').data
        self.assertIn(str(payment.pk), [row['id'] for row in rows])
