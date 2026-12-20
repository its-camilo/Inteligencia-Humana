"""Webhook de eventos de Pagos a Terceros (POST payments/wompi/payouts/webhook/). Ningún caso toca la red.

Corre con: DB_ENGINE=sqlite python manage.py test payments.test_payouts_webhook
"""
from django.test import override_settings

from notifications.models import InAppNotification

from . import payouts, wompi
from .models import PayoutRequest
from .test_wompi_dispersions import BANKS, CREDS, DispersionBase, created

EVENTS_SECRET = 'payouts-events-secreto-falso-123'
RECAUDO_SECRET = 'test_events_recaudo_FAKE'
URL = '/api/payments/wompi/payouts/webhook/'
TX_PROPERTIES = ['transaction.id', 'transaction.status', 'transaction.amountInCents']
PAYOUT_PROPERTIES = ['payout.id', 'payout.status', 'payout.amountInCents']
FAILURE = {'code': 'C01', 'description': 'La cuenta no existe o está inactiva'}


def signed(event: dict, properties: list[str], secret: str) -> dict:
    event['signature'] = {'properties': properties, 'checksum': ''}
    event['signature']['checksum'] = wompi.event_checksum(event, secret)
    return event


@override_settings(**CREDS, WOMPI_PAYOUTS_EVENTS_SECRET=EVENTS_SECRET, WOMPI_EVENTS_SECRET=RECAUDO_SECRET)
class PayoutWebhookTests(DispersionBase):
    def setUp(self):
        super().setUp()
        # La solicitud queda enviada por Wompi (Nequi, lote "pay-nequi-1"), como en producción.
        self.fake = self.wompi({('GET', '/banks'): [BANKS], ('POST', '/payouts'): [created('pay-nequi-1')]})
        self.approve()
        self.sent = self.payout()
        self.assertEqual((self.sent.status, self.sent.wompi_payout_id), (PayoutRequest.Status.SENT, 'pay-nequi-1'))

    # --- ayudantes ---

    def tutor_cents(self, payout=None):
        return (payout or self.payout()).tutor_amount * 100

    def tx_event(self, status='APPROVED', *, payout_id='pay-nequi-1', amount=None, failure=None, secret=EVENTS_SECRET):
        tx = {'id': 'tx-breb-1', 'payoutId': payout_id, 'status': status, 'currency': 'COP',
              'amountInCents': self.tutor_cents() if amount is None else amount,
              'payee': {'name': 'Tutora Uno', 'accountType': 'AHORROS'}, 'createdAt': '2026-12-14T10:00:00.000Z'}
        if failure is not None:
            tx['failureReason'] = failure
        event = {'event': 'transaction.updated', 'data': {'transaction': tx},
                 'timestamp': 1781055930000, 'sentAt': '2026-12-14T10:00:01.000Z'}
        return signed(event, TX_PROPERTIES, secret)

    def payout_event(self, status='TOTAL_PAYMENT', *, batch_id='pay-nequi-1', reference=None, amount=None,
                     secret=EVENTS_SECRET):
        batch = {'id': batch_id, 'reference': reference or f'ih-payout-{self.sent.pk}-nequi', 'status': status,
                 'currency': 'COP', 'amountInCents': self.tutor_cents() if amount is None else amount,
                 'totalTransactions': 1}
        event = {'event': 'payout.updated', 'data': {'payout': batch},
                 'timestamp': 1781055128600, 'sentAt': '2026-12-14T10:00:01.000Z'}
        return signed(event, PAYOUT_PROPERTIES, secret)

    def post(self, event, checksum=None):
        self.client.force_authenticate(None)
        header = event.get('signature', {}).get('checksum', '') if checksum is None else checksum
        return self.client.post(URL, event, format='json', HTTP_X_EVENT_CHECKSUM=header)

    def state(self):
        p = self.payout()
        return (p.status, p.wompi_status, p.wompi_payout_id, p.dispersion_error, p.sent_on, p.transfer_reference)

    def tutor_notices(self):
        return InAppNotification.objects.filter(recipient=self.tutor).count()

    # --- firma y configuración ---

    def test_valid_signature_confirms_a_sent_payout(self):
        r = self.post(self.tx_event('APPROVED'))
        self.assertEqual(r.status_code, 200)
        p = self.payout()
        self.assertEqual((p.status, p.wompi_status, p.dispersion_error), (PayoutRequest.Status.SENT, 'APPROVED', ''))
        self.assertEqual(p.transfer_reference, 'Wompi Nequi pay-nequi-1')

    def test_bad_signature_is_403_and_changes_nothing(self):
        before = self.state()
        event = self.tx_event('FAILED', failure=FAILURE)
        event['data']['transaction']['status'] = 'APPROVED'  # lo que cambió en tránsito: la firma ya no cuadra
        self.assertEqual(self.post(event).status_code, 403)
        self.assertEqual(self.state(), before)

    def test_header_must_match_the_body_checksum(self):
        before = self.state()
        self.assertEqual(self.post(self.tx_event('FAILED', failure=FAILURE), checksum='0' * 64).status_code, 403)
        self.assertEqual(self.state(), before)

    def test_recaudo_secret_does_not_validate_payout_events(self):
        before = self.state()
        self.assertEqual(self.post(self.tx_event('FAILED', failure=FAILURE, secret=RECAUDO_SECRET)).status_code, 403)
        self.assertEqual(self.state(), before)

    def test_without_secret_is_503(self):
        before = self.state()
        with override_settings(WOMPI_PAYOUTS_EVENTS_SECRET=''):
            r = self.post(self.tx_event('FAILED', failure=FAILURE))
        self.assertEqual((r.status_code, r.json()['code']), (503, 'PAYOUTS_DISABLED'))
        self.assertEqual(self.state(), before)

    # --- veredictos ---

    def test_failed_transaction_sends_the_payout_back_to_manual_review_without_redispersing(self):
        r = self.post(self.tx_event('FAILED', failure=FAILURE))
        self.assertEqual(r.status_code, 200)
        p = self.payout()
        self.assertEqual((p.status, p.wompi_status, p.sent_on, p.transfer_reference),
                         (PayoutRequest.Status.APPROVED, 'FAILED', None, ''))
        self.assertIn('C01', p.dispersion_error)
        self.assertIn('La cuenta no existe', p.dispersion_error)
        self.assertEqual(p.wompi_payout_id, 'pay-nequi-1')  # se conserva para saber qué lote falló
        self.assertEqual(len(self.fake.posts()), 1)  # solo la dispersión original, nunca otra
        self.assertIsNone(payouts._claim_for_wompi(p.pk))

    def test_rejected_batch_sends_the_payout_back_to_manual_review(self):
        self.assertEqual(self.post(self.payout_event('REJECTED')).status_code, 200)
        p = self.payout()
        self.assertEqual((p.status, p.wompi_status), (PayoutRequest.Status.APPROVED, 'REJECTED'))
        self.assertTrue(p.dispersion_error)

    def test_payout_event_matches_by_our_reference_when_the_send_was_uncertain(self):
        # Timeout al enviar: la solicitud quedó sin id de Wompi y pendiente de envío a mano.
        PayoutRequest.objects.filter(pk=self.sent.pk).update(
            status=PayoutRequest.Status.APPROVED, wompi_payout_id='', sent_on=None, transfer_reference='',
            dispersion_error='No hubo respuesta de Wompi.')
        InAppNotification.objects.filter(recipient=self.tutor).delete()  # en el caso real aún no había aviso de envío
        r = self.post(self.payout_event('TOTAL_PAYMENT', batch_id='lote-uuid-9'))
        self.assertEqual(r.status_code, 200)
        p = self.payout()
        self.assertEqual((p.status, p.wompi_status, p.wompi_payout_id, p.dispersion_error),
                         (PayoutRequest.Status.SENT, 'TOTAL_PAYMENT', 'lote-uuid-9', ''))
        self.assertEqual(p.transfer_reference, 'Wompi lote-uuid-9')
        self.assertEqual(self.tutor_notices(), 1)  # el tutor se entera de que ya le enviaron
        self.assertEqual(len(self.fake.posts()), 1)

    def test_manual_send_plus_wompi_confirmation_is_flagged_as_possible_double_payment(self):
        PayoutRequest.objects.filter(pk=self.sent.pk).update(transfer_reference='Transferencia manual 14 dic')
        r = self.post(self.payout_event('TOTAL_PAYMENT'))
        self.assertEqual(r.status_code, 200)
        p = self.payout()
        self.assertEqual(p.status, PayoutRequest.Status.SENT)
        self.assertIn('posible pago doble', p.dispersion_error)

    def test_processing_states_change_nothing(self):
        before = self.state()
        for event in (self.tx_event('PROCESSING'), self.payout_event('PENDING_APPROVAL')):
            self.assertEqual(self.post(event).status_code, 200)
        self.assertEqual(self.state(), before)

    # --- idempotencia y casos raros ---

    def test_repeated_event_does_not_duplicate_changes(self):
        self.assertEqual(self.post(self.tx_event('APPROVED')).status_code, 200)
        first = self.state()
        self.assertEqual(self.post(self.tx_event('APPROVED')).status_code, 200)
        self.assertEqual(self.post(self.payout_event('TOTAL_PAYMENT')).status_code, 200)  # mismo veredicto, otro evento
        self.assertEqual(self.state(), first)

    def test_repeated_failure_does_not_reopen_or_notify_twice(self):
        self.assertEqual(self.post(self.tx_event('FAILED', failure=FAILURE)).status_code, 200)
        first = self.state()
        self.assertEqual(self.post(self.tx_event('FAILED', failure=FAILURE)).status_code, 200)
        self.assertEqual(self.state(), first)
        self.assertEqual(len(self.fake.posts()), 1)

    def test_conflicting_verdict_is_ignored_and_the_first_one_wins(self):
        self.assertEqual(self.post(self.tx_event('APPROVED')).status_code, 200)
        before = self.state()
        self.assertEqual(self.post(self.tx_event('FAILED', failure=FAILURE)).status_code, 200)
        self.assertEqual(self.state(), before)

    def test_unknown_reference_is_200_and_changes_nothing(self):
        before = self.state()
        r1 = self.post(self.tx_event('APPROVED', payout_id='lote-que-no-existe'))
        r2 = self.post(self.payout_event('TOTAL_PAYMENT', batch_id='x', reference='ih-payout-999999-nequi'))
        self.assertEqual((r1.status_code, r2.status_code), (200, 200))
        self.assertEqual(self.state(), before)

    def test_amount_that_does_not_match_the_dispersion_is_ignored(self):
        before = self.state()
        self.assertEqual(self.post(self.tx_event('FAILED', failure=FAILURE, amount=100)).status_code, 200)
        self.assertEqual(self.state(), before)

    def test_unknown_event_type_is_200(self):
        event = signed({'event': 'otro.evento', 'data': {}, 'timestamp': 1}, [], EVENTS_SECRET)
        self.assertEqual(self.post(event).status_code, 200)

    def test_apply_returns_what_happened(self):
        self.assertEqual(payouts.apply_wompi_event(self.tx_event('APPROVED')), 'confirmed')
        self.assertEqual(payouts.apply_wompi_event(self.tx_event('APPROVED')), 'duplicate')
        self.assertEqual(payouts.apply_wompi_event(self.tx_event('FAILED', failure=FAILURE)), 'conflict')
        self.assertEqual(payouts.apply_wompi_event(self.tx_event('APPROVED', payout_id='nadie')), 'unknown')

    def test_failure_text_keeps_wompi_code_and_reason_without_stray_spaces(self):
        self.assertIn('(C01 La cuenta no existe o está inactiva)',
                      payouts._failure_text({'code': 'C01', 'description': 'La cuenta no existe o está inactiva'}, 'FAILED'))
        self.assertIn('(solo texto)', payouts._failure_text({'description': 'solo texto'}, 'FAILED'))
        self.assertNotIn('Wompi reportó el envío como FAILED (', payouts._failure_text({}, 'FAILED'))
