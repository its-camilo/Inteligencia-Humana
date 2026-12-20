"""Devoluciones enviadas por Pagos a Terceros antes del 14 dic 2026, y el veredicto de Wompi sobre ellas.

La plataforma ya no devuelve dinero por su cuenta (eso lo prueba `payments.tests.AdminRefundTests`). Este módulo cubre
solo los pagos que quedaron con un envío de devolución: el webhook de Pagos a Terceros les aplica el veredicto final.
Ningún caso toca la red: el webhook no llama a Wompi.
Corre con: DB_ENGINE=sqlite python manage.py test payments.test_refund_dispersions
"""
from unittest import mock

from django.test import override_settings
from django.utils import timezone

from accounts import services as account_services
from tutoring import services as tutoring_services

from .models import Payment
from .test_payouts_webhook import EVENTS_SECRET, PAYOUT_PROPERTIES, TX_PROPERTIES, URL, signed
from .test_wompi_dispersions import CREDS
from .tests import KEYS, PaymentBase


@override_settings(**KEYS, **CREDS, WOMPI_PAYOUTS_EVENTS_SECRET=EVENTS_SECRET)
class RefundDispersionWebhookTests(PaymentBase):
    """El veredicto de Pagos a Terceros sobre una devolución: se aplica al pago, sin duplicar ni reenviar."""

    def setUp(self):
        super().setUp()
        self.admin, _ = account_services.create_local_admin('admin', 'una-clave-larga-y-unica-1')
        self.checkout()
        self.payment = self.pay()
        with self.captureOnCommitCallbacks(execute=True):
            tutoring_services.cancel_session(self.learner, self.session.pk)
        self.legacy_dispersion_sent('nequi-1')

    def legacy_dispersion_sent(self, payout_id: str):
        """Estado de un pago cuya devolución se envió por Pagos a Terceros antes del cambio: candado puesto, sin veredicto."""
        Payment.objects.filter(pk=self.payment.pk).update(refund_dispersion_attempted_at=timezone.now(),
                                                          refund_id=payout_id)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.refund_status, 'PENDING')

    def mark_by_hand(self):
        self.client.force_authenticate(self.admin)
        r = self.client.post(f'/api/admin/payments/{self.payment.pk}/mark-refunded/')
        self.payment.refresh_from_db()
        return r

    def tx_event(self, status, *, payout_id='nequi-1', amount=None):
        tx = {'id': 'tx-1', 'payoutId': payout_id, 'status': status, 'currency': 'COP',
              'amountInCents': self.payment.amount_in_cents if amount is None else amount}
        return signed({'event': 'transaction.updated', 'data': {'transaction': tx}, 'timestamp': 1781055930000},
                      TX_PROPERTIES, EVENTS_SECRET)

    def lot_event(self, status, *, amount=None, reference=None):
        lot = {'id': 'nequi-1', 'reference': reference or f'ih-refund-{self.payment.pk}-nequi', 'status': status,
               'currency': 'COP', 'amountInCents': self.payment.amount_in_cents if amount is None else amount}
        return signed({'event': 'payout.updated', 'data': {'payout': lot}, 'timestamp': 1781055128600},
                      PAYOUT_PROPERTIES, EVENTS_SECRET)

    def post_event(self, event):
        self.client.force_authenticate(None)
        with mock.patch('payments.wompi.requests.post') as wompi_post, \
                mock.patch('payments.dispersions.requests.post') as payout_post:
            r = self.client.post(URL, event, format='json')
        wompi_post.assert_not_called()
        payout_post.assert_not_called()  # el webhook nunca reenvía
        return r

    def test_a_failed_dispersion_reopens_the_refund_with_the_reason(self):
        event = self.lot_event('FAILED')
        event['data']['payout']['failureReason'] = {'code': 'C01', 'description': 'Cuenta inactiva'}
        self.assertEqual(self.post_event(signed(event, PAYOUT_PROPERTIES, EVENTS_SECRET)).status_code, 200)
        self.payment.refresh_from_db()
        self.assertEqual((self.payment.refund_status, self.payment.refund_verdict), ('PENDING', 'FAILED'))
        self.assertIn('Cuenta inactiva', self.payment.refund_error)
        self.assertIsNone(self.payment.refunded_at)

    def test_a_reopened_refund_can_be_marked_by_hand_once(self):
        self.post_event(self.lot_event('FAILED'))
        self.assertEqual(self.mark_by_hand().status_code, 200)
        self.assertEqual(self.payment.refund_status, 'REFUNDED')
        self.assertEqual(self.mark_by_hand().status_code, 409)

    def test_a_confirmed_dispersion_records_the_verdict_once(self):
        self.assertEqual(self.post_event(self.tx_event('APPROVED')).status_code, 200)
        self.payment.refresh_from_db()
        self.assertEqual((self.payment.refund_status, self.payment.refund_verdict), ('REFUNDED', 'CONFIRMED'))
        refunded_at = self.payment.refunded_at
        self.assertEqual(self.post_event(self.tx_event('APPROVED')).status_code, 200)  # repetido
        self.payment.refresh_from_db()
        self.assertEqual((self.payment.refund_verdict, self.payment.refunded_at), ('CONFIRMED', refunded_at))

    def test_a_later_contrary_verdict_is_logged_and_ignored(self):
        self.post_event(self.tx_event('APPROVED'))
        self.post_event(self.tx_event('FAILED'))
        self.payment.refresh_from_db()
        self.assertEqual((self.payment.refund_status, self.payment.refund_verdict), ('REFUNDED', 'CONFIRMED'))

    def test_a_failure_after_the_admin_marked_it_refunded_does_not_reopen_it(self):
        self.assertEqual(self.mark_by_hand().status_code, 200)
        self.post_event(self.lot_event('FAILED'))
        self.payment.refresh_from_db()
        self.assertEqual((self.payment.refund_status, self.payment.refund_verdict), ('REFUNDED', 'FAILED'))
        self.assertEqual(self.payment.refund_error, '')
        self.assertEqual(self.mark_by_hand().status_code, 409)

    def test_a_confirmation_after_the_admin_marked_it_keeps_the_refund_terminal(self):
        self.mark_by_hand()
        refunded_at = self.payment.refunded_at
        self.post_event(self.tx_event('APPROVED'))
        self.payment.refresh_from_db()
        self.assertEqual((self.payment.refund_status, self.payment.refund_verdict, self.payment.refunded_at),
                         ('REFUNDED', 'CONFIRMED', refunded_at))

    def test_lot_event_with_the_reference_finds_the_payment_when_the_id_is_not_saved_yet(self):
        Payment.objects.filter(pk=self.payment.pk).update(refund_id='')
        self.post_event(self.lot_event('TOTAL_PAYMENT'))
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.refund_verdict, 'CONFIRMED')

    def test_an_amount_that_does_not_match_is_ignored(self):
        self.post_event(self.tx_event('FAILED', amount=1))
        self.payment.refresh_from_db()
        self.assertEqual((self.payment.refund_status, self.payment.refund_verdict), ('PENDING', ''))

    def test_a_pending_status_changes_nothing(self):
        self.post_event(self.lot_event('PROCESSING'))
        self.payment.refresh_from_db()
        self.assertEqual((self.payment.refund_status, self.payment.refund_verdict), ('PENDING', ''))
