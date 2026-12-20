"""Envío automático al tutor por Wompi (Pagos a Terceros). Ningún caso toca la red: `requests` se simula.

Corre con: DB_ENGINE=sqlite python manage.py test payments.test_wompi_dispersions
"""
import re
from unittest.mock import patch

import requests
from django.test import override_settings
from django.utils import timezone

from . import dispersions, payouts
from .models import PayoutEmail, PayoutRequest
from .test_payouts import PayoutBase

KEY = 'clave-falsa-de-pruebas-123'
CREDS = dict(WOMPI_PAYOUTS_API_KEY=KEY, WOMPI_PAYOUTS_USER_PRINCIPAL_ID='00000000-0000-0000-0000-00000000abcd',
             WOMPI_PAYOUTS_ACCOUNT_ID='acc-0000', WOMPI_PAYOUTS_BASE_URL='')
NO_CREDS = dict(CREDS, WOMPI_PAYOUTS_API_KEY='', WOMPI_PAYOUTS_USER_PRINCIPAL_ID='')
PHONE = '3001234567'


class Resp:
    """Respuesta HTTP mínima: código y cuerpo JSON."""

    def __init__(self, status, body=None):
        self.status_code, self._body = status, body

    def json(self):
        if self._body is None:
            raise ValueError('sin JSON')
        return self._body


def ok(data, status=200):
    return Resp(status, {'status': status, 'code': 'OK', 'message': 'Solicitud ejecutada correctamente.', 'data': data})


def created(payout_id, success=1, failed=0):
    return ok({'payoutId': payout_id, 'transactions': 1, 'success': success, 'failed': failed}, 201)


BANKS = ok([{'id': 'bank-nequi', 'code': '1507', 'name': 'NEQUI'},
            {'id': 'bank-bancolombia', 'code': '1007', 'name': 'BANCOLOMBIA'}])
NO_NEQUI_BANKS = ok([{'id': 'bank-bancolombia', 'code': '1007', 'name': 'BANCOLOMBIA'}])
RESOLVED = ok({'holderName': 'MAR*** GOM*** RUI***', 'financialEntity': {'name': 'NEQUI', 'code': '507'},
               'keyType': 'PHONE', 'keyValue': '300***4567'})


class FakeWompi:
    """Simula la API de Wompi. Cada ruta responde en orden; la última respuesta se repite."""

    def __init__(self, routes):
        self.routes = {k: list(v) for k, v in routes.items()}
        self.calls = []

    def __call__(self, method, url, **kwargs):
        path = re.search(r'/v[12](/.*)$', url).group(1)
        self.calls.append({'method': method, 'path': path, 'body': kwargs.get('json'),
                           'headers': kwargs.get('headers', {})})
        queue = self.routes.get((method, path))
        if not queue:
            raise AssertionError(f'Ruta sin respuesta simulada: {method} {path}')
        item = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(item, Exception):
            raise item
        return item

    def posts(self, path='/payouts'):
        return [c for c in self.calls if c['method'] == 'POST' and c['path'] == path]


class DispersionBase(PayoutBase):
    def setUp(self):
        super().setUp()
        dispersions.reset_cache()
        self.tutor.phone = '+57 300 123 4567'
        self.tutor.save(update_fields=['phone'])
        self.request_payout()
        self.opinion(self.l1)
        self.opinion(self.l2)
        self.assertEqual(self.payout().status, PayoutRequest.Status.IN_REVIEW)

    def wompi(self, routes):
        fake = FakeWompi(routes)
        for method, target in (('GET', 'payments.dispersions.requests.get'),
                               ('POST', 'payments.dispersions.requests.post')):
            patcher = patch(target, side_effect=lambda url, _m=method, **kw: fake(_m, url, **kw))
            patcher.start()
            self.addCleanup(patcher.stop)
        return fake

    def approve(self):
        payouts.approve(self.admin, self.payout().pk)
        return self.payout()


@override_settings(**CREDS)
class NequiAndFallbackTests(DispersionBase):
    def test_nequi_gets_the_tutor_phone_and_the_amount_in_cents(self):
        fake = self.wompi({('GET', '/banks'): [BANKS], ('POST', '/payouts'): [created('pay-nequi-1')]})
        payout = self.approve()

        self.assertEqual((payout.amount, payout.tutor_amount), (50000, 35000))  # dos pagos de $25.000; el tutor recibe 70 %
        self.assertEqual((payout.status, payout.wompi_payout_id, payout.sent_by_id), (PayoutRequest.Status.SENT,
                                                                                       'pay-nequi-1', None))
        self.assertEqual(payout.transfer_reference, 'Wompi Nequi pay-nequi-1')
        self.assertEqual(payout.sent_on, timezone.localdate())
        self.assertEqual(payout.dispersion_error, '')

        body = fake.posts()[0]['body']
        tx = body['transactions'][0]
        self.assertEqual(tx['amount'], 3500000)  # centavos: 70 % de $50.000
        self.assertEqual((tx['bankId'], tx['accountType'], tx['accountNumber']), ('bank-nequi', 'AHORROS', PHONE))
        self.assertEqual(body['accountId'], 'acc-0000')
        self.assertEqual(body['paymentType'], 'OTHER')
        headers = fake.posts()[0]['headers']
        self.assertEqual(headers['idempotency-key'], f'ih-payout-{payout.pk}-nequi')
        self.assertEqual(headers['x-api-key'], KEY)
        self.assertFalse([c for c in fake.calls if '/breb/' in c['path']])

    def test_nequi_rejected_falls_back_to_breb_with_the_phone_as_key(self):
        fake = self.wompi({
            ('GET', '/banks'): [BANKS],
            ('POST', '/payouts'): [Resp(400, {'status': 400, 'code': '400', 'message': ['accountNumber invalido']}),
                                   created('pay-breb-1')],
            ('POST', '/breb/keys/resolve'): [ok({'keyValue': '300***4567'})],
        })
        payout = self.approve()

        self.assertEqual(payout.status, PayoutRequest.Status.SENT)
        self.assertEqual(payout.transfer_reference, 'Wompi Bre-B pay-breb-1')
        nequi_call, breb_call = fake.posts()
        self.assertEqual(breb_call['headers']['idempotency-key'], f'ih-payout-{payout.pk}-breb')
        tx = breb_call['body']['transactions'][0]
        self.assertEqual((tx['key'], tx['amount'], tx['email']), (PHONE, 3500000, self.tutor.email))
        self.assertNotIn('bankId', tx)
        resolve = [c for c in fake.calls if c['path'] == '/breb/keys/resolve'][0]
        self.assertEqual(resolve['body'], {'keyValue': PHONE, 'keyType': 'PHONE'})
        self.assertEqual(nequi_call['headers']['idempotency-key'], f'ih-payout-{payout.pk}-nequi')

    def test_nequi_missing_from_the_bank_list_goes_straight_to_breb(self):
        fake = self.wompi({
            ('GET', '/banks'): [NO_NEQUI_BANKS],
            ('POST', '/breb/keys/resolve'): [RESOLVED],
            ('POST', '/payouts'): [created('pay-breb-2')],
        })
        payout = self.approve()

        self.assertEqual(payout.transfer_reference, 'Wompi Bre-B pay-breb-2')
        self.assertEqual(len(fake.posts()), 1)
        self.assertEqual(fake.posts()[0]['body']['transactions'][0]['key'], PHONE)

    def test_a_nequi_batch_with_a_failed_transaction_counts_as_rejected(self):
        # Wompi responde 201 con failed=1 cuando la transacción no pasa validación: no salió nada.
        fake = self.wompi({
            ('GET', '/banks'): [BANKS],
            ('POST', '/payouts'): [created('pay-x', success=0, failed=1), created('pay-breb-3')],
            ('POST', '/breb/keys/resolve'): [RESOLVED],
        })
        payout = self.approve()
        self.assertEqual(payout.transfer_reference, 'Wompi Bre-B pay-breb-3')
        self.assertEqual(len(fake.posts()), 2)

    def test_the_tutor_gets_an_email_that_says_wompi_sent_the_payment(self):
        self.wompi({('GET', '/banks'): [BANKS], ('POST', '/payouts'): [created('pay-mail-1')]})
        payout = self.approve()
        mail = PayoutEmail.objects.get(payout=payout, dedupe_key__contains=':SENT:')
        self.assertIn('Enviamos tu pago por Wompi.', mail.body)


@override_settings(**CREDS)
class FailureAndSafetyTests(DispersionBase):
    def test_uncertain_nequi_failure_does_not_fall_back_to_breb(self):
        # Un 500 no dice si Wompi creó la dispersión. Con otra clave, Bre-B podría pagar otra vez.
        fake = self.wompi({('GET', '/banks'): [BANKS], ('POST', '/payouts'): [Resp(500, {'code': 'EXC_001'})]})
        payout = self.approve()

        self.assertEqual(payout.status, PayoutRequest.Status.APPROVED)
        self.assertEqual(len(fake.posts()), 1)
        self.assertFalse([c for c in fake.calls if '/breb/' in c['path']])
        self.assertIn('No sabemos si Wompi envió', payout.dispersion_error)
        self.assertIsNotNone(payout.dispersion_attempted_at)

    def test_timeout_is_uncertain_and_keeps_the_request_for_a_manual_check(self):
        fake = self.wompi({('GET', '/banks'): [BANKS],
                           ('POST', '/payouts'): [requests.Timeout('demorado')]})
        payout = self.approve()

        self.assertEqual(payout.status, PayoutRequest.Status.APPROVED)
        self.assertEqual(len(fake.posts()), 1)
        self.assertIn('No hubo respuesta', payout.dispersion_error)

    def test_409_duplicate_key_is_never_retried_with_another_key(self):
        fake = self.wompi({('GET', '/banks'): [BANKS], ('POST', '/payouts'): [Resp(409, {'code': 'EXC_022'})]})
        payout = self.approve()
        self.assertEqual(payout.status, PayoutRequest.Status.APPROVED)
        self.assertEqual(len(fake.posts()), 1)
        self.assertIn('ya tiene una dispersión', payout.dispersion_error)

    def test_a_success_without_readable_body_is_uncertain_not_rejected(self):
        # Un 201 sin cuerpo podría ser una dispersión creada: no se intenta Bre-B.
        fake = self.wompi({('GET', '/banks'): [BANKS], ('POST', '/payouts'): [Resp(201, None)]})
        payout = self.approve()
        self.assertEqual(payout.status, PayoutRequest.Status.APPROVED)
        self.assertEqual(len(fake.posts()), 1)
        self.assertFalse([c for c in fake.calls if '/breb/' in c['path']])
        self.assertIn('No sabemos si Wompi envió', payout.dispersion_error)

    def test_retrying_never_sends_the_payment_twice(self):
        fake = self.wompi({('GET', '/banks'): [BANKS], ('POST', '/payouts'): [created('pay-once')]})
        payout = self.approve()
        payouts._send_by_wompi(payout.pk, self.admin)  # un reintento después del éxito
        payouts._send_by_wompi(payout.pk, self.admin)
        self.assertEqual(len(fake.posts()), 1)
        self.assertEqual(self.payout().wompi_payout_id, 'pay-once')

    def test_retrying_after_an_uncertain_failure_does_not_send_again(self):
        fake = self.wompi({('GET', '/banks'): [BANKS], ('POST', '/payouts'): [Resp(503, {})]})
        payout = self.approve()
        payouts._send_by_wompi(payout.pk, self.admin)
        self.assertEqual(len(fake.posts()), 1)

    def test_api_key_never_shows_up_in_the_error_message(self):
        self.wompi({('GET', '/banks'): [Resp(401, {'message': 'Unauthorized'})],
                    ('POST', '/breb/keys/resolve'): [Resp(401, {'message': 'Unauthorized'})]})
        payout = self.approve()
        self.assertEqual(payout.status, PayoutRequest.Status.APPROVED)
        self.assertNotIn(KEY, payout.dispersion_error)
        self.assertIn('401', payout.dispersion_error)

    def test_without_credentials_nothing_is_sent_and_nothing_fails(self):
        with override_settings(**NO_CREDS), patch('payments.dispersions.requests.post') as post, \
                patch('payments.dispersions.requests.get') as get:
            payout = self.approve()
        post.assert_not_called()
        get.assert_not_called()
        self.assertEqual(payout.status, PayoutRequest.Status.APPROVED)
        self.assertEqual((payout.dispersion_error, payout.dispersion_attempted_at), ('', None))

    def test_without_a_valid_phone_the_payment_stays_for_manual_sending(self):
        self.tutor.phone = ''
        self.tutor.save(update_fields=['phone'])
        with patch('payments.dispersions.requests.post') as post, patch('payments.dispersions.requests.get') as get:
            payout = self.approve()
        post.assert_not_called()
        get.assert_not_called()
        self.assertEqual(payout.status, PayoutRequest.Status.APPROVED)
        self.assertIn('celular', payout.dispersion_error)
        self.assertIsNone(payout.dispersion_attempted_at)

        # El administrador lo envía a mano como antes.
        payouts.mark_sent(self.admin, payout.pk, timezone.localdate(), 'TRF-MANUAL-1')
        payout = self.payout()
        self.assertEqual((payout.status, payout.transfer_reference), (PayoutRequest.Status.SENT, 'TRF-MANUAL-1'))

    def test_a_charge_that_changes_after_approval_is_not_sent(self):
        # approve() ya compara el monto. Aquí el cobro cambia justo entre la aprobación y el envío.
        self.payout_in_review = self.payout()
        PayoutRequest.objects.filter(pk=self.payout_in_review.pk).update(status=PayoutRequest.Status.APPROVED)
        self.pay(self.free_rider, cents=100)
        with patch('payments.dispersions.requests.post') as post, patch('payments.dispersions.requests.get') as get:
            payouts._send_by_wompi(self.payout_in_review.pk, self.admin)
        post.assert_not_called()
        get.assert_not_called()
        self.assertIn('El cobro cambió', self.payout().dispersion_error)
        self.assertIsNone(self.payout().dispersion_attempted_at)


class DispersionClientTests(DispersionBase):
    def test_phone_is_accepted_in_common_formats_and_rejected_otherwise(self):
        for raw in ['300 123 4567', '+57 300-123-4567', '573001234567', '(300) 123 4567']:
            self.assertEqual(dispersions.normalize_phone(raw), PHONE, raw)
        for raw in ['', '123', '2001234567', '+1 300 123 4567', None]:
            self.assertIsNone(dispersions.normalize_phone(raw), raw)

    @override_settings(**CREDS)
    def test_banks_and_the_account_are_looked_up_once_per_process(self):
        fake = self.wompi({('GET', '/banks'): [BANKS], ('POST', '/payouts'): [created('p-1'), created('p-2')]})
        dispersions.send_to_tutor(payout_id=1, session_id=1, name='A', email='a@unal.edu.co', phone=PHONE,
                                  amount_pesos=1000)
        dispersions.send_to_tutor(payout_id=2, session_id=1, name='A', email='a@unal.edu.co', phone=PHONE,
                                  amount_pesos=1000)
        self.assertEqual(len([c for c in fake.calls if c['path'] == '/banks']), 1)
        self.assertEqual(len(fake.posts()), 2)

    @override_settings(**dict(CREDS, WOMPI_PAYOUTS_ACCOUNT_ID=''))
    def test_without_an_account_setting_the_wompi_account_is_found_in_accounts(self):
        fake = self.wompi({
            ('GET', '/banks'): [BANKS],
            ('GET', '/accounts'): [ok([{'id': 'acc-wompi', 'bankCode': 'WOMPI', 'status': 'ACTIVE'}])],
            ('POST', '/payouts'): [created('p-acc')],
        })
        dispersions.send_to_tutor(payout_id=3, session_id=1, name='A', email='a@unal.edu.co', phone=PHONE,
                                  amount_pesos=1000)
        self.assertEqual(fake.posts()[0]['body']['accountId'], 'acc-wompi')

    @override_settings(**dict(CREDS, WOMPI_PAYOUTS_ACCOUNT_ID=''))
    def test_no_account_found_is_a_clear_rejection(self):
        self.wompi({('GET', '/banks'): [BANKS], ('GET', '/accounts'): [ok([])],
                    ('POST', '/breb/keys/resolve'): [RESOLVED]})
        with self.assertRaises(dispersions.DispersionError) as ctx:
            dispersions.send_to_tutor(payout_id=4, session_id=1, name='A', email='a@unal.edu.co', phone=PHONE,
                                      amount_pesos=1000)
        self.assertIn('WOMPI_PAYOUTS_ACCOUNT_ID', str(ctx.exception))
        self.assertTrue(ctx.exception.rejected)
