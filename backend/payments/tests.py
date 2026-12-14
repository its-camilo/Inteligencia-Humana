"""Pagos con Wompi: firma de integridad, checkout, webhook firmado, estado de pago y reembolsos.

Los valores de prueba de la firma salen de los ejemplos de la documentación oficial de Wompi.
Los secretos de aquí son inventados para las pruebas. Corre con: python manage.py test payments
"""
import json
from datetime import timedelta
from unittest import mock
from urllib.parse import parse_qs, urlparse

import requests
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from accounts import services as account_services
from accounts.models import AdminAuditLog
from config import testing
from config.errors import DomainError
from payments import services, wompi
from payments.models import Payment
from tutoring import services as tutoring_services
from tutoring.models import TutoringSession

KEYS = dict(WOMPI_ENV='sandbox', WOMPI_PUBLIC_KEY='pub_test_FAKE', WOMPI_PRIVATE_KEY='prv_test_FAKE',
            WOMPI_EVENTS_SECRET='test_events_FAKE', WOMPI_INTEGRITY_SECRET='test_integrity_FAKE',
            WOMPI_REDIRECT_URL='https://front.example/pago')


class OfficialExamplesTests(APITestCase):
    """Los ejemplos de https://docs.wompi.co/en/docs/colombia/widget-checkout-web/ y /eventos/."""

    def test_integrity_signature_matches_the_documented_example(self):
        sig = wompi.integrity_signature('sk8-438k4-xmxm392-sn2m', 2490000, 'COP', 'prod_integrity_Z5mMke9x0k8gpErbDqwrJXMqsI6SFli6')
        self.assertEqual(sig, '37c8407747e595535433ef8f6a811d853cd943046624a0ec04662b17bbf33bf5')

    def test_event_checksum_follows_the_documented_algorithm(self):
        """SHA256(valores de `properties` + timestamp + secreto), con la cadena exacta del ejemplo oficial.

        El hash que la página de Wompi imprime para ese ejemplo (3476DDA5...) no corresponde a su propia
        cadena: SHA256 de "1234-1610641025-49201APPROVED44900001530291411prod_events_..." es el de abajo.
        """
        event = {'event': 'transaction.updated', 'timestamp': 1530291411,
                 'data': {'transaction': {'id': '1234-1610641025-49201', 'status': 'APPROVED', 'amount_in_cents': 4490000}},
                 'signature': {'properties': ['transaction.id', 'transaction.status', 'transaction.amount_in_cents'],
                               'checksum': '5A18EC5E8FDB7DF463E9F94774CBA8F583BA21BD04A09CEFF2EA68A4BC0AEFBE'}}
        secret = 'prod_events_OcHnIzeBl5socpwByQ4hA52Em3USQ93Z'
        self.assertEqual(wompi.event_checksum(event, secret).upper(), event['signature']['checksum'])
        self.assertTrue(wompi.verify_event(event, secret))
        self.assertTrue(wompi.verify_event(event, secret, header_checksum=event['signature']['checksum'].lower()))

    def test_properties_order_comes_from_the_event_not_from_the_code(self):
        event = {'timestamp': 1, 'data': {'transaction': {'id': 'A', 'status': 'B', 'amount_in_cents': 3}},
                 'signature': {'properties': ['transaction.status', 'transaction.id'], 'checksum': ''}}
        self.assertEqual(wompi.event_checksum(event, 's'), wompi._sha256('BA1s'))


class VerifyEventTests(APITestCase):
    def signed(self, **changes):
        event = {'event': 'transaction.updated', 'timestamp': 1700000000,
                 'data': {'transaction': {'id': 'T-1', 'status': 'APPROVED', 'amount_in_cents': 1000000}},
                 'signature': {'properties': ['transaction.id', 'transaction.status', 'transaction.amount_in_cents']}}
        event['signature']['checksum'] = wompi.event_checksum(event, 'secreto')
        event.update(changes)
        return event

    def test_valid_event(self):
        self.assertTrue(wompi.verify_event(self.signed(), 'secreto'))

    def test_wrong_secret_changed_data_or_changed_timestamp_fail(self):
        self.assertFalse(wompi.verify_event(self.signed(), 'otro'))
        tampered = self.signed()
        tampered['data']['transaction']['amount_in_cents'] = 1
        self.assertFalse(wompi.verify_event(tampered, 'secreto'))
        self.assertFalse(wompi.verify_event(self.signed(timestamp=1), 'secreto'))

    def test_missing_pieces_fail_without_raising(self):
        for event in ({}, {'signature': {}}, {'signature': {'properties': ['x.y'], 'checksum': 'a'}, 'data': {}, 'timestamp': 1},
                      {'signature': 'texto'}, {'signature': {'properties': ['transaction.id'], 'checksum': 'a'},
                                               'data': {'transaction': 'no-dict'}, 'timestamp': 1}):
            self.assertFalse(wompi.verify_event(event, 'secreto'), event)

    def test_empty_secret_never_validates(self):
        event = self.signed()
        event['signature']['checksum'] = wompi.event_checksum(event, '')
        self.assertFalse(wompi.verify_event(event, ''))

    def test_header_must_match_the_body_checksum_when_present(self):
        self.assertFalse(wompi.verify_event(self.signed(), 'secreto', header_checksum='deadbeef'))


def wompi_data(data, status_code=200):
    return mock.Mock(status_code=status_code, json=lambda: {'data': data})


@override_settings(**KEYS)
class PaymentBase(APITestCase):
    def setUp(self):
        cache.clear()
        # Ninguna prueba toca la red: por defecto Wompi "no conoce" ninguna transacción.
        self.wompi_get = mock.patch('payments.wompi.requests.get', return_value=wompi_data([])).start()
        self.addCleanup(mock.patch.stopall)
        self.tutor = testing.tutor('tutor@unal.edu.co', name='Tutora Uno')
        self.learner = testing.account('aprendiz@unal.edu.co', 'Aprendiz Uno')
        self.session = testing.scheduled_session(self.tutor, self.learner, price=25000, paid=False)

    def checkout(self, user=None, session=None):
        self.client.force_authenticate(user or self.learner)
        return self.client.post('/api/payments/checkout/', {'session_id': (session or self.session).pk}, format='json')

    def event(self, payment, status='APPROVED', amount=None, secret='test_events_FAKE', **tx):
        transaction = {'id': f'TX-{payment.pk}', 'status': status, 'amount_in_cents': amount or payment.amount_in_cents,
                       'currency': 'COP', 'reference': payment.reference, 'payment_method_type': 'CARD', **tx}
        event = {'event': 'transaction.updated', 'data': {'transaction': transaction}, 'timestamp': 1700000000,
                 'sent_at': '2026-12-09T10:00:00.000Z',
                 'signature': {'properties': ['transaction.id', 'transaction.status', 'transaction.amount_in_cents']}}
        event['signature']['checksum'] = wompi.event_checksum(event, secret)
        return event

    def webhook(self, event, header=True):
        self.client.force_authenticate(None)
        headers = {'HTTP_X_EVENT_CHECKSUM': event.get('signature', {}).get('checksum', '')} if header else {}
        return self.client.post('/api/payments/wompi/webhook/', event, format='json', **headers)

    def pay(self):
        payment = Payment.objects.get()
        self.assertEqual(self.webhook(self.event(payment)).status_code, 200)
        payment.refresh_from_db()
        return payment


class CheckoutTests(PaymentBase):
    def test_checkout_returns_a_signed_wompi_url_for_the_published_price(self):
        r = self.checkout()
        self.assertEqual(r.status_code, 201)
        self.assertEqual((r.data['amount'], r.data['currency']), (25000, 'COP'))
        url = urlparse(r.data['checkout_url'])
        self.assertEqual((url.scheme, url.netloc, url.path), ('https', 'checkout.wompi.co', '/p/'))
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        self.assertEqual(q['public-key'], 'pub_test_FAKE')
        self.assertEqual((q['currency'], q['amount-in-cents']), ('COP', '2500000'))
        self.assertEqual(q['reference'], r.data['reference'])
        self.assertEqual(q['redirect-url'], 'https://front.example/pago')
        self.assertEqual(q['signature:integrity'],
                         wompi.integrity_signature(q['reference'], 2500000, 'COP', 'test_integrity_FAKE'))
        self.assertNotIn('test_integrity_FAKE', r.data['checkout_url'])  # el secreto nunca viaja
        self.assertNotIn('prv_test_FAKE', json.dumps(r.data))

    def test_payment_row_is_created_pending_with_a_unique_reference(self):
        first = self.checkout().data
        Payment.objects.update(created_at=timezone.now() - timedelta(hours=2))  # el primer intento caducó
        second = self.checkout().data
        self.assertNotEqual(first['reference'], second['reference'])
        self.assertEqual(Payment.objects.filter(status='PENDING').count(), 2)
        self.assertRegex(first['reference'], r'^[A-Za-z0-9_-]+$')

    def test_without_keys_payments_are_off(self):
        with override_settings(WOMPI_PUBLIC_KEY='', WOMPI_INTEGRITY_SECRET=''):
            r = self.checkout()
        self.assertEqual((r.status_code, r.data['code']), (503, 'PAYMENTS_DISABLED'))
        self.assertFalse(Payment.objects.exists())

    def test_checkout_is_off_when_the_private_key_is_missing(self):
        # Antes bastaban la llave pública y el secreto de integridad: se cobraba y luego no se podía reembolsar.
        with override_settings(WOMPI_PRIVATE_KEY=''):
            r = self.checkout()
        self.assertEqual((r.status_code, r.data['code']), (503, 'PAYMENTS_DISABLED'))
        self.assertFalse(Payment.objects.exists())

    def test_redirect_is_optional(self):
        with override_settings(WOMPI_REDIRECT_URL=''):
            url = self.checkout().data['checkout_url']
        self.assertNotIn('redirect-url', url)

    def test_only_the_learner_pays(self):
        self.assertEqual(self.checkout(self.tutor).status_code, 403)
        self.assertEqual(self.checkout(testing.account('otro@unal.edu.co')).status_code, 403)

    def test_requires_login_and_a_valid_session_id(self):
        self.client.force_authenticate(None)
        self.assertEqual(self.client.post('/api/payments/checkout/', {'session_id': 1}, format='json').status_code, 401)
        self.client.force_authenticate(self.learner)
        self.assertEqual(self.client.post('/api/payments/checkout/', {}, format='json').status_code, 400)
        self.assertEqual(self.client.post('/api/payments/checkout/', {'session_id': 'x'}, format='json').status_code, 400)
        self.assertEqual(self.client.post('/api/payments/checkout/', {'session_id': 99999}, format='json').status_code, 404)

    def test_free_sessions_have_nothing_to_pay(self):
        free = testing.scheduled_session(self.tutor, testing.account('b@unal.edu.co'), days=8, price=0)
        r = self.checkout(Payment and free.participants.get(role='LEARNER').account, free)
        self.assertEqual((r.status_code, r.data['code']), (400, 'FREE'))

    def test_cancelled_and_completed_sessions_are_not_payable(self):
        tutoring_services.cancel_session(self.tutor, self.session.pk)
        self.assertEqual(self.checkout().data['code'], 'STATE')

    def test_cannot_pay_twice(self):
        self.checkout()
        self.pay()
        r = self.checkout()
        self.assertEqual((r.status_code, r.data['code']), (409, 'ALREADY_PAID'))

    def test_can_try_again_after_a_declined_payment(self):
        self.checkout()
        payment = Payment.objects.get()
        self.webhook(self.event(payment, 'DECLINED'))
        self.assertEqual(self.checkout().status_code, 201)


@override_settings(**KEYS)
class WebhookTests(PaymentBase):
    def setUp(self):
        super().setUp()
        self.checkout()
        self.payment = Payment.objects.get()

    def test_valid_approved_event_marks_the_payment_paid(self):
        r = self.webhook(self.event(self.payment, payment_method_type='NEQUI'))
        self.assertEqual(r.status_code, 200)
        self.payment.refresh_from_db()
        self.assertEqual((self.payment.status, self.payment.payment_method, self.payment.wompi_transaction_id),
                         ('APPROVED', 'NEQUI', f'TX-{self.payment.pk}'))
        self.assertIsNotNone(self.payment.paid_at)

    def test_invalid_signature_is_rejected_and_changes_nothing(self):
        r = self.webhook(self.event(self.payment, secret='otro-secreto'))
        self.assertEqual((r.status_code, r.data['code']), (403, 'BAD_SIGNATURE'))
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, 'PENDING')

    def test_forged_status_with_a_valid_looking_checksum_for_other_data_is_rejected(self):
        event = self.event(self.payment, 'DECLINED')
        event['data']['transaction']['status'] = 'APPROVED'  # alguien cambia el estado en tránsito
        self.assertEqual(self.webhook(event).status_code, 403)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, 'PENDING')

    def test_header_that_disagrees_with_the_body_is_rejected(self):
        self.client.force_authenticate(None)
        r = self.client.post('/api/payments/wompi/webhook/', self.event(self.payment), format='json',
                             HTTP_X_EVENT_CHECKSUM='0' * 64)
        self.assertEqual(r.status_code, 403)

    def test_header_is_optional_because_the_body_carries_the_checksum(self):
        self.assertEqual(self.webhook(self.event(self.payment), header=False).status_code, 200)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, 'APPROVED')

    def test_garbage_bodies_are_rejected(self):
        self.client.force_authenticate(None)
        self.assertEqual(self.client.post('/api/payments/wompi/webhook/', ['x'], format='json').status_code, 403)
        self.assertEqual(self.client.post('/api/payments/wompi/webhook/', {}, format='json').status_code, 403)

    def test_without_the_events_secret_it_answers_503_so_wompi_retries(self):
        with override_settings(WOMPI_EVENTS_SECRET=''):
            r = self.webhook(self.event(self.payment))
        self.assertEqual(r.status_code, 503)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, 'PENDING')

    def test_amount_mismatch_is_ignored(self):
        self.assertEqual(self.webhook(self.event(self.payment, amount=100)).status_code, 200)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, 'PENDING')

    def test_currency_mismatch_is_ignored(self):
        self.assertEqual(self.webhook(self.event(self.payment, currency='USD')).status_code, 200)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, 'PENDING')

    def test_unknown_reference_is_acknowledged_without_effect(self):
        self.assertEqual(self.webhook(self.event(self.payment, reference='NO-EXISTE')).status_code, 200)
        self.assertEqual(Payment.objects.filter(status='APPROVED').count(), 0)

    def test_other_event_types_are_acknowledged_and_ignored(self):
        event = self.event(self.payment)
        event['event'] = 'nequi_token.updated'
        self.assertEqual(self.webhook(event).status_code, 200)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, 'PENDING')

    def test_repeated_delivery_is_idempotent(self):
        event = self.event(self.payment)
        self.webhook(event)
        first = Payment.objects.get().paid_at
        self.assertEqual(self.webhook(event).status_code, 200)
        self.assertEqual(Payment.objects.get().paid_at, first)

    def test_final_state_does_not_flip_back(self):
        self.webhook(self.event(self.payment))
        self.webhook(self.event(self.payment, 'DECLINED'))
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, 'APPROVED')

    def test_declined_is_recorded(self):
        self.webhook(self.event(self.payment, 'DECLINED'))
        self.payment.refresh_from_db()
        self.assertEqual((self.payment.status, self.payment.paid_at), ('DECLINED', None))

    def test_wompi_voiding_an_approved_payment_marks_it_refunded(self):
        self.webhook(self.event(self.payment))
        self.webhook(self.event(self.payment, 'VOIDED'))
        self.payment.refresh_from_db()
        self.assertEqual((self.payment.status, self.payment.refund_status), ('VOIDED', 'REFUNDED'))

    def test_webhook_needs_no_session_and_ignores_csrf(self):
        from rest_framework.test import APIClient
        client = APIClient(enforce_csrf_checks=True)
        event = self.event(self.payment)
        r = client.post('/api/payments/wompi/webhook/', event, format='json',
                        HTTP_X_EVENT_CHECKSUM=event['signature']['checksum'])
        self.assertEqual(r.status_code, 200)

    def test_payment_approved_after_cancellation_waits_for_the_admin(self):
        tutoring_services.cancel_session(self.tutor, self.session.pk)
        with mock.patch('payments.wompi.requests.post') as post, \
                self.captureOnCommitCallbacks(execute=True):
            self.webhook(self.event(self.payment))
        post.assert_not_called()  # nunca se devuelve sin que el admin lo pida
        self.payment.refresh_from_db()
        self.assertEqual((self.payment.status, self.payment.refund_status), ('APPROVED', 'PENDING'))


@override_settings(**KEYS)
class StatusTests(PaymentBase):
    def status(self, user, session=None):
        self.client.force_authenticate(user)
        return self.client.get(f'/api/payments/sessions/{(session or self.session).pk}/')

    def test_learner_status_follows_the_payment(self):
        self.assertEqual(self.status(self.learner).data['my_status'], 'NOT_PAID')
        self.checkout()
        self.assertEqual(self.status(self.learner).data['my_status'], 'PENDING')
        self.pay()
        r = self.status(self.learner)
        self.assertEqual((r.data['my_status'], r.data['price']), ('PAID', 25000))
        self.assertEqual(r.data['payments'][0]['status'], 'APPROVED')

    def test_declined_status(self):
        self.checkout()
        self.webhook(self.event(Payment.objects.get(), 'DECLINED'))
        self.assertEqual(self.status(self.learner).data['my_status'], 'DECLINED')

    def test_tutor_sees_the_payments_of_the_session_without_my_status(self):
        self.checkout()
        self.pay()
        r = self.status(self.tutor)
        self.assertEqual(r.status_code, 200)
        self.assertNotIn('my_status', r.data)
        self.assertEqual([p['status'] for p in r.data['payments']], ['APPROVED'])
        self.assertNotIn('reference', r.data['payments'][0])

    def test_one_learner_cannot_see_another_learners_payment(self):
        post = testing.offer(self.tutor, days=9, capacity=2, price=8000)
        other = testing.account('otra@unal.edu.co')
        for who in (self.learner, other):
            tutoring_services.respond(who, post.pk, '', charge=False)
        group = post.sessions.get()
        self.checkout(other, group)
        self.assertEqual(self.status(self.learner, group).data['payments'], [])

    def test_outsiders_and_anonymous_cannot_read(self):
        self.assertEqual(self.status(testing.account('intruso@unal.edu.co')).status_code, 403)
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(f'/api/payments/sessions/{self.session.pk}/').status_code, 401)

    def test_my_payments_lists_only_mine(self):
        self.checkout()
        self.client.force_authenticate(self.learner)
        self.assertEqual(len(self.client.get('/api/payments/mine/').data), 1)
        self.client.force_authenticate(self.tutor)
        self.assertEqual(self.client.get('/api/payments/mine/').data, [])


@override_settings(**KEYS)
class RefundTests(PaymentBase):
    """Cancelar o entregar un cupo solo deja el pago \"por reembolsar\". Ningún evento llama a Wompi."""

    def setUp(self):
        super().setUp()
        self.checkout()
        self.payment = self.pay()

    def cancel(self):
        with self.captureOnCommitCallbacks(execute=True):
            tutoring_services.cancel_session(self.learner, self.session.pk)
        self.payment.refresh_from_db()

    def test_cancelling_leaves_the_payment_for_the_admin_without_calling_wompi(self):
        with mock.patch('payments.wompi.requests.post') as post:
            self.cancel()
        post.assert_not_called()
        self.assertEqual((self.payment.refund_status, self.payment.refund_id), ('PENDING', ''))
        self.assertIsNone(self.payment.refunded_at)
        self.assertEqual(TutoringSession.objects.get(pk=self.session.pk).status, 'CANCELLED')

    def test_learner_status_says_the_refund_is_under_review(self):
        self.cancel()
        self.client.force_authenticate(self.learner)
        self.assertEqual(self.client.get(f'/api/payments/sessions/{self.session.pk}/').data['my_status'], 'REFUND_PENDING')

    def test_unpaid_and_pending_payments_are_not_refunded(self):
        other = testing.scheduled_session(self.tutor, testing.account('b@unal.edu.co'), days=8, paid=False)
        self.checkout(other.participants.get(role='LEARNER').account, other)
        with mock.patch('payments.wompi.requests.post') as post, self.captureOnCommitCallbacks(execute=True):
            tutoring_services.cancel_session(self.tutor, other.pk)
        post.assert_not_called()
        self.assertEqual(Payment.objects.get(session=other).refund_status, 'NONE')

    def test_withdrawing_the_post_leaves_the_payment_for_the_admin(self):
        with mock.patch('payments.wompi.requests.post') as post, self.captureOnCommitCallbacks(execute=True):
            tutoring_services.cancel_post(self.tutor, self.session.post_id)
        post.assert_not_called()
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.refund_status, 'PENDING')

    def test_completed_sessions_are_not_refunded(self):
        other = testing.scheduled_session(self.tutor, testing.account('b@unal.edu.co'), days=8, paid=False)
        learner = other.participants.get(role='LEARNER').account
        self.checkout(learner, other)
        paid = Payment.objects.get(session=other)
        self.webhook(self.event(paid))
        testing.move_to_past(other)
        with mock.patch('payments.wompi.requests.post') as post, self.captureOnCommitCallbacks(execute=True):
            with self.assertRaises(DomainError):
                tutoring_services.cancel_session(learner, other.pk)
        post.assert_not_called()
        self.assertEqual(Payment.objects.get(pk=paid.pk).refund_status, 'NONE')

    def test_a_learner_leaving_a_group_class_gets_their_own_refund_only(self):
        post = testing.offer(self.tutor, days=9, capacity=2, price=8000)
        other = testing.account('otra@unal.edu.co')
        for who in (self.learner, other):
            tutoring_services.respond(who, post.pk, '', charge=False)
        group = post.sessions.get()
        for who in (self.learner, other):
            self.checkout(who, group)
        for p in Payment.objects.filter(session=group):
            self.webhook(self.event(p))
        with mock.patch('payments.wompi.requests.post') as http, self.captureOnCommitCallbacks(execute=True):
            self.client.force_authenticate(self.learner)
            self.assertEqual(self.client.post(f'/api/posts/{post.pk}/leave/').status_code, 204)
        http.assert_not_called()
        self.assertEqual(Payment.objects.get(session=group, payer=self.learner).refund_status, 'PENDING')
        self.assertEqual(Payment.objects.get(session=group, payer=other).refund_status, 'NONE')
        self.assertEqual(TutoringSession.objects.get(pk=group.pk).status, 'SCHEDULED')


@override_settings(**KEYS)
class AdminRefundTests(PaymentBase):
    """La devolución la hace la administración por fuera de la plataforma. La plataforma no llama a Wompi para devolver."""

    def setUp(self):
        super().setUp()
        self.admin, _ = account_services.create_local_admin('admin', 'una-clave-larga-y-unica-1')
        self.checkout()
        self.payment = self.pay()
        with override_settings(WOMPI_PRIVATE_KEY=''), self.captureOnCommitCallbacks(execute=True):
            tutoring_services.cancel_session(self.learner, self.session.pk)
        self.client.force_authenticate(self.admin)

    def mark(self):
        """Pulsa «Marcar como devuelto a mano» y revisa que no salga ninguna llamada a Wompi."""
        with mock.patch('payments.wompi.requests.post') as wompi_post, \
                mock.patch('payments.dispersions.requests.post') as payout_post, \
                mock.patch('payments.dispersions.requests.get') as payout_get:
            r = self.client.post(f'/api/admin/payments/{self.payment.pk}/mark-refunded/')
        self.payment.refresh_from_db()
        wompi_post.assert_not_called()
        payout_post.assert_not_called()
        payout_get.assert_not_called()
        return r

    def test_pending_refunds_are_listed_for_the_admin_only(self):
        rows = self.client.get('/api/admin/payments/refunds/').data
        self.assertEqual([r['id'] for r in rows], [str(self.payment.pk)])
        self.assertEqual((rows[0]['payer_name'], rows[0]['amount']), ('Aprendiz Uno', 25000))
        self.assertEqual(rows[0]['payer_email'], 'aprendiz@unal.edu.co')
        self.assertEqual(rows[0]['payer_phone'], '')

    def test_refund_row_shows_the_payers_phone(self):
        self.learner.phone = '300 123 4567'
        self.learner.save(update_fields=['phone'])
        rows = self.client.get('/api/admin/payments/refunds/').data
        self.assertEqual(rows[0]['payer_phone'], '300 123 4567')
        self.client.force_authenticate(self.learner)
        self.assertEqual(self.client.get('/api/admin/payments/refunds/').status_code, 403)

    def test_the_wompi_refund_endpoint_no_longer_exists_and_calls_nothing(self):
        with mock.patch('payments.wompi.requests.post') as wompi_post, \
                mock.patch('payments.dispersions.requests.post') as payout_post:
            r = self.client.post(f'/api/admin/payments/{self.payment.pk}/refund/')
        self.assertEqual(r.status_code, 404)
        wompi_post.assert_not_called()
        payout_post.assert_not_called()
        self.payment.refresh_from_db()
        self.assertEqual((self.payment.refund_status, self.payment.refund_id), ('PENDING', ''))

    def test_marking_a_refund_done_by_hand_makes_no_call_to_wompi(self):
        r = self.mark()
        self.assertEqual((r.status_code, r.data['refund_status']), (200, 'REFUNDED'))
        self.assertIsNotNone(self.payment.refunded_at)

    def test_admin_can_mark_a_manual_refund_and_it_is_audited(self):
        self.mark()
        entry = AdminAuditLog.objects.get(action='REFUND_MARKED')
        self.assertEqual((entry.actor, entry.target_type, entry.target_id), (self.admin, 'payment', str(self.payment.pk)))
        self.assertIn('25000 COP', entry.detail)

    def test_marking_a_refunded_payment_again_is_a_conflict_and_changes_nothing(self):
        self.mark()
        refunded_at = self.payment.refunded_at
        r = self.mark()
        self.assertEqual((r.status_code, r.data['code']), (409, 'ALREADY_REFUNDED'))
        self.payment.refresh_from_db()
        self.assertEqual((self.payment.refund_status, self.payment.refunded_at), ('REFUNDED', refunded_at))
        self.assertEqual(AdminAuditLog.objects.filter(action='REFUND_MARKED').count(), 1)

    def test_a_payment_without_refund_cannot_be_marked(self):
        Payment.objects.filter(pk=self.payment.pk).update(refund_status='NONE')
        r = self.mark()
        self.assertEqual((r.status_code, r.data['code']), (400, 'STATE'))
        self.assertFalse(AdminAuditLog.objects.filter(action='REFUND_MARKED').exists())

    def test_a_refunded_payment_is_not_listed_so_it_has_no_actions(self):
        self.mark()
        self.assertEqual(self.client.get('/api/admin/payments/refunds/').data, [])

    def test_refund_with_an_ambiguous_old_dispersion_is_marked_once_by_hand(self):
        # Pago que quedó con un intento de devolución por Pagos a Terceros sin veredicto (el candado).
        Payment.objects.filter(pk=self.payment.pk).update(refund_dispersion_attempted_at=timezone.now(),
                                                          refund_error='Wompi respondió 500. Revisa el panel de Wompi.')
        r = self.mark()
        self.assertEqual((r.status_code, self.payment.refund_status), (200, 'REFUNDED'))
        self.assertEqual(self.mark().status_code, 409)

    def test_a_refunded_payment_is_not_put_back_up_for_refund_by_later_events(self):
        self.mark()
        self.assertEqual(services.refund_for_sessions([self.session.pk]), [])
        self.assertEqual(services.refund_for_seat(self.learner.pk, [], self.session.pk), [])
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.refund_status, 'REFUNDED')

    def test_a_refund_in_progress_can_be_marked_by_hand(self):
        Payment.objects.filter(pk=self.payment.pk).update(refund_status='PROCESSING')
        self.assertEqual(self.mark().status_code, 200)
        self.assertEqual(self.payment.refund_status, 'REFUNDED')

    def test_learner_sees_refunded_after_the_admin_marks_it(self):
        self.mark()
        self.client.force_authenticate(self.learner)
        self.assertEqual(self.client.get(f'/api/payments/sessions/{self.session.pk}/').data['my_status'], 'REFUNDED')

    def test_regular_users_cannot_act_on_refunds(self):
        self.client.force_authenticate(self.learner)
        self.assertEqual(self.client.post(f'/api/admin/payments/{self.payment.pk}/mark-refunded/').status_code, 403)


class NoSecretsInRepoTests(APITestCase):
    def test_keys_default_to_empty_so_payments_are_off_without_environment(self):
        import os
        import re
        from pathlib import Path
        from django.conf import settings
        if not any(k.startswith('WOMPI_') for k in os.environ):
            for name in ('WOMPI_PUBLIC_KEY', 'WOMPI_PRIVATE_KEY', 'WOMPI_EVENTS_SECRET', 'WOMPI_INTEGRITY_SECRET'):
                self.assertEqual(getattr(settings, name), '', name)
            self.assertFalse(wompi.is_configured())
        # Ningún módulo de la app trae una llave de Wompi. Este archivo se excluye: contiene los
        # valores de ejemplo públicos de la documentación oficial, que tienen la misma forma.
        pattern = re.compile(r'(?:pub|prv)_(?:test|prod)_[A-Za-z0-9]{10,}|(?:prod|test)_(?:events|integrity)_[A-Za-z0-9]{10,}')
        for path in (p for p in Path(settings.BASE_DIR).glob('payments/**/*.py') if p.name != 'tests.py'):
            self.assertIsNone(pattern.search(path.read_text()), path)


class ConfigurationTests(APITestCase):
    def configured(self, **changes):
        with override_settings(**{**KEYS, **changes}):
            return wompi.is_configured()

    def test_all_four_keys_of_the_same_environment_are_required(self):
        self.assertTrue(self.configured())
        for name in ('WOMPI_PUBLIC_KEY', 'WOMPI_PRIVATE_KEY', 'WOMPI_EVENTS_SECRET', 'WOMPI_INTEGRITY_SECRET'):
            self.assertFalse(self.configured(**{name: ''}), name)

    def test_a_key_from_the_other_environment_disables_payments(self):
        self.assertFalse(self.configured(WOMPI_PUBLIC_KEY='pub_prod_FAKE'))
        self.assertFalse(self.configured(WOMPI_PRIVATE_KEY='prv_prod_FAKE'))
        self.assertFalse(self.configured(WOMPI_INTEGRITY_SECRET='prod_integrity_FAKE'))
        self.assertFalse(self.configured(WOMPI_EVENTS_SECRET='prod_events_FAKE'))
        self.assertFalse(self.configured(WOMPI_ENV='production'))  # llaves de pruebas con entorno de producción

    def test_production_needs_production_keys(self):
        prod = dict(WOMPI_ENV='production', WOMPI_PUBLIC_KEY='pub_prod_X', WOMPI_PRIVATE_KEY='prv_prod_X',
                    WOMPI_EVENTS_SECRET='prod_events_X', WOMPI_INTEGRITY_SECRET='prod_integrity_X')
        self.assertTrue(self.configured(**prod))
        self.assertFalse(self.configured(**{**prod, 'WOMPI_PUBLIC_KEY': 'pub_test_X'}))

    def test_unknown_environment_is_not_treated_as_sandbox(self):
        self.assertFalse(self.configured(WOMPI_ENV='prod'))

    def test_issues_name_the_setting_but_never_print_its_value(self):
        with override_settings(**{**KEYS, 'WOMPI_PRIVATE_KEY': 'prv_prod_SECRETO'}):
            issues = ' '.join(wompi.configuration_issues())
        self.assertIn('WOMPI_PRIVATE_KEY', issues)
        self.assertNotIn('SECRETO', issues)


@override_settings(**KEYS)
class SingleCheckoutTests(PaymentBase):
    def age(self, **kw):
        Payment.objects.update(created_at=timezone.now() - timedelta(**kw))

    def test_an_open_checkout_is_reused_instead_of_creating_another(self):
        first, second = self.checkout().data, self.checkout().data
        self.assertEqual(first['reference'], second['reference'])
        self.assertEqual(first['checkout_url'], second['checkout_url'])
        self.assertEqual(Payment.objects.count(), 1)

    def test_an_expired_checkout_gets_a_new_reference(self):
        first = self.checkout().data
        self.age(minutes=services.CHECKOUT_TTL.seconds // 60 + 1)
        second = self.checkout().data
        self.assertNotEqual(first['reference'], second['reference'])

    def test_a_declined_attempt_is_not_reused(self):
        first = self.checkout().data
        self.webhook(self.event(Payment.objects.get(), 'DECLINED'))
        self.assertNotEqual(self.checkout().data['reference'], first['reference'])

    def test_another_learner_does_not_share_my_checkout(self):
        post = testing.offer(self.tutor, days=9, capacity=2, price=8000)
        other = testing.account('otra@unal.edu.co')
        for who in (self.learner, other):
            tutoring_services.respond(who, post.pk, '', charge=False)
        group = post.sessions.get()
        self.assertNotEqual(self.checkout(self.learner, group).data['reference'], self.checkout(other, group).data['reference'])

    def test_a_late_approval_wompi_already_knows_blocks_a_new_checkout(self):
        """El webhook se perdió: Wompi aprobó, pero aquí seguía pendiente y vencido. No se abre otro cobro."""
        self.checkout()
        payment = Payment.objects.get()
        self.age(hours=2)
        self.wompi_get.return_value = wompi_data([{'id': 'TX-9', 'status': 'APPROVED', 'reference': payment.reference,
                                                   'amount_in_cents': payment.amount_in_cents, 'currency': 'COP',
                                                   'payment_method_type': 'CARD', 'created_at': '2026-12-09T10:00:00Z'}])
        r = self.checkout()
        self.assertEqual((r.status_code, r.data['code']), (409, 'ALREADY_PAID'))
        self.assertEqual(Payment.objects.count(), 1)
        payment.refresh_from_db()
        self.assertEqual(payment.status, 'APPROVED')

    def test_wompi_being_down_does_not_block_a_checkout(self):
        self.checkout()
        self.age(hours=2)
        self.wompi_get.side_effect = requests.ConnectionError()
        self.assertEqual(self.checkout().status_code, 201)


@override_settings(**KEYS)
class DoublePaymentTests(PaymentBase):
    def two_attempts(self):
        self.checkout()
        Payment.objects.update(created_at=timezone.now() - timedelta(hours=2))
        self.checkout()
        return list(Payment.objects.order_by('id'))

    def test_the_second_approved_payment_waits_for_the_admin(self):
        first, second = self.two_attempts()
        self.webhook(self.event(first))
        with mock.patch('payments.wompi.requests.post') as post, \
                self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.webhook(self.event(second)).status_code, 200)
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual((first.status, first.refund_status), ('APPROVED', 'NONE'))
        self.assertEqual((second.status, second.refund_status), ('APPROVED', 'PENDING'))
        post.assert_not_called()

    def test_learner_still_sees_the_live_payment_as_paid(self):
        first, second = self.two_attempts()
        self.webhook(self.event(first))
        with mock.patch('payments.wompi.requests.post') as wompi_post, \
                self.captureOnCommitCallbacks(execute=True):
            self.webhook(self.event(second))
        wompi_post.assert_not_called()
        self.assertEqual(services.my_status(self.session, self.learner), 'PAID')

    def test_the_duplicate_is_not_sent_to_wompi_when_the_webhook_arrives(self):
        first, second = self.two_attempts()
        self.webhook(self.event(first))
        with mock.patch('payments.wompi.requests.post', side_effect=requests.ConnectionError()) as post, \
                self.captureOnCommitCallbacks(execute=True):
            self.webhook(self.event(second))
        post.assert_not_called()
        second.refresh_from_db()
        self.assertEqual((second.refund_status, second.refund_error), ('PENDING', ''))

    def test_repeated_delivery_of_the_duplicate_stays_a_single_pending_refund(self):
        first, second = self.two_attempts()
        self.webhook(self.event(first))
        event = self.event(second)
        with mock.patch('payments.wompi.requests.post') as post, \
                self.captureOnCommitCallbacks(execute=True):
            self.webhook(event)
            self.webhook(event)
        post.assert_not_called()
        self.assertEqual(Payment.objects.get(pk=second.pk).refund_status, 'PENDING')

    def test_database_refuses_two_live_approved_payments(self):
        first, second = self.two_attempts()
        Payment.objects.filter(pk=first.pk).update(status='APPROVED')
        with self.assertRaises(IntegrityError), transaction.atomic():
            Payment.objects.filter(pk=second.pk).update(status='APPROVED')

    def test_paying_again_after_a_refund_is_allowed(self):
        first, second = self.two_attempts()
        self.webhook(self.event(first))
        Payment.objects.filter(pk=first.pk).update(refund_status='REFUNDED')  # p. ej. entregó el cupo y lo recuperó
        self.assertEqual(self.webhook(self.event(second)).status_code, 200)
        second.refresh_from_db()
        self.assertEqual((second.status, second.refund_status), ('APPROVED', 'NONE'))


def wompi_tx(payment, status='APPROVED', **extra):
    return {'id': f'TX-{payment.pk}', 'status': status, 'reference': payment.reference, 'currency': 'COP',
            'amount_in_cents': payment.amount_in_cents, 'payment_method_type': 'PSE',
            'created_at': '2026-12-09T10:00:00Z', **extra}


@override_settings(**KEYS)
class ConfirmReturnTests(PaymentBase):
    def setUp(self):
        super().setUp()
        self.checkout()
        self.payment = Payment.objects.get()

    def confirm(self, user=None, **body):
        self.client.force_authenticate(user or self.learner)
        return self.client.post('/api/payments/confirm/', {'session_id': self.session.pk, **body}, format='json')

    def test_transaction_id_from_the_redirect_is_verified_with_wompi_not_trusted(self):
        self.wompi_get.return_value = wompi_data(wompi_tx(self.payment))
        r = self.confirm(transaction_id='TX-1')
        self.assertEqual((r.status_code, r.data['my_status']), (200, 'PAID'))
        url = self.wompi_get.call_args.args[0]
        self.assertEqual(url, 'https://sandbox.wompi.co/v1/transactions/TX-1')
        self.payment.refresh_from_db()
        self.assertEqual((self.payment.status, self.payment.payment_method), ('APPROVED', 'PSE'))

    def test_without_transaction_id_it_looks_the_payment_up_by_reference(self):
        self.wompi_get.return_value = wompi_data([wompi_tx(self.payment, 'DECLINED', created_at='2026-12-09T09:00:00Z'),
                                                  wompi_tx(self.payment, 'APPROVED')])
        self.assertEqual(self.confirm().data['my_status'], 'PAID')  # gana la transacción más reciente
        self.assertEqual(self.wompi_get.call_args.kwargs['params'], {'reference': self.payment.reference})

    def test_a_transaction_of_someone_elses_payment_is_ignored(self):
        other = testing.account('otro@unal.edu.co')
        other_session = testing.scheduled_session(self.tutor, other, days=8, price=5000, paid=False)
        self.client.force_authenticate(other)
        self.client.post('/api/payments/checkout/', {'session_id': other_session.pk}, format='json')
        theirs = Payment.objects.get(payer=other)
        self.wompi_get.return_value = wompi_data(wompi_tx(theirs))
        r = self.confirm(transaction_id='TX-ajena')  # el aprendiz de otra tutoría intenta aplicar un pago ajeno
        self.assertEqual(r.data['my_status'], 'PENDING')
        theirs.refresh_from_db()
        self.assertEqual(theirs.status, 'PENDING')

    def test_amount_that_does_not_match_is_not_applied(self):
        self.wompi_get.return_value = wompi_data(wompi_tx(self.payment, amount_in_cents=100))
        self.assertEqual(self.confirm(transaction_id='TX-1').data['my_status'], 'PENDING')

    def test_wompi_failure_leaves_the_payment_pending_without_an_error(self):
        self.wompi_get.side_effect = requests.ConnectionError()
        r = self.confirm(transaction_id='TX-1')
        self.assertEqual((r.status_code, r.data['my_status']), (200, 'PENDING'))

    def test_confirming_twice_is_harmless(self):
        self.wompi_get.return_value = wompi_data(wompi_tx(self.payment))
        self.confirm(transaction_id='TX-1')
        paid_at = Payment.objects.get().paid_at
        self.assertEqual(self.confirm(transaction_id='TX-1').data['my_status'], 'PAID')
        self.assertEqual(Payment.objects.get().paid_at, paid_at)

    def test_a_transaction_id_cannot_smuggle_path_segments(self):
        for bad in ('../refunds', 'a/b', 'x y', 'a' * 61, 5):
            self.assertEqual(self.confirm(transaction_id=bad).status_code, 400, bad)
        self.wompi_get.assert_not_called()

    def test_only_the_learner_can_confirm_and_login_is_required(self):
        self.assertEqual(self.confirm(self.tutor).status_code, 403)
        self.client.force_authenticate(None)
        self.assertEqual(self.client.post('/api/payments/confirm/', {'session_id': 1}, format='json').status_code, 401)
        self.client.force_authenticate(self.learner)
        self.assertEqual(self.client.post('/api/payments/confirm/', {}, format='json').status_code, 400)

    def test_it_does_not_call_wompi_when_payments_are_off(self):
        with override_settings(WOMPI_PRIVATE_KEY=''):
            r = self.confirm(transaction_id='TX-1')
        self.assertEqual(r.status_code, 200)
        self.wompi_get.assert_not_called()


@override_settings(**KEYS)
class SyncPendingCommandTests(PaymentBase):
    def run_command(self, *args):
        from io import StringIO

        from django.core.management import call_command
        out = StringIO()
        call_command('sync_pending_payments', *args, stdout=out)
        return out.getvalue()

    def test_it_resolves_old_pending_payments_and_skips_fresh_ones(self):
        self.checkout()
        payment = Payment.objects.get()
        self.wompi_get.return_value = wompi_data([wompi_tx(payment)])
        self.run_command()  # recién creado: aún no se consulta
        self.wompi_get.assert_not_called()
        Payment.objects.update(created_at=timezone.now() - timedelta(minutes=10))
        self.assertIn('Resueltos: 1', self.run_command())
        payment.refresh_from_db()
        self.assertEqual(payment.status, 'APPROVED')
        self.run_command()  # segunda corrida: nada pendiente, no repite nada
        self.assertEqual(self.wompi_get.call_count, 1)

    def test_it_ignores_payments_older_than_the_limit(self):
        self.checkout()
        Payment.objects.update(created_at=timezone.now() - timedelta(days=10))
        self.run_command()
        self.wompi_get.assert_not_called()

    def test_without_wompi_keys_it_finishes_without_failing(self):
        with override_settings(WOMPI_PUBLIC_KEY=''):
            self.assertIn('sin configurar', self.run_command())
