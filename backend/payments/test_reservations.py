"""Pago de una reserva: checkout por cupo apartado, aprobación que confirma el cupo y reembolso si ya no se puede.

Las firmas y respuestas de Wompi se simulan con los mismos helpers de payments/tests.py. Ninguna prueba
toca la red. Corre con: python manage.py test payments.test_reservations
"""
from datetime import timedelta
from unittest import mock

from django.core.cache import cache
from django.core.management import call_command
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from config import testing
from payments import wompi
from payments.models import Payment
from payments.tests import KEYS, ok_refund, wompi_data
from tutoring import services as tutoring_services
from tutoring.models import PostResponse, SessionParticipant, TutoringSession


@override_settings(**KEYS)
class ReservationPaymentBase(APITestCase):
    def setUp(self):
        cache.clear()
        self.wompi_get = mock.patch('payments.wompi.requests.get', return_value=wompi_data([])).start()
        self.addCleanup(mock.patch.stopall)
        self.tutor = testing.tutor('tutora@unal.edu.co', name='Tutora Uno')
        self.learner = testing.account('aprendiz@unal.edu.co', 'Aprendiz Uno')
        self.other = testing.account('otro@unal.edu.co', 'Otro Aprendiz')
        self.tutor2 = testing.tutor('tutor2@unal.edu.co', name='Tutor Dos')
        self.post = testing.offer(self.tutor, capacity=1, price=20000)
        self.response = tutoring_services.respond(self.learner, self.post.pk, '')

    def checkout(self, user=None, response=None):
        self.client.force_authenticate(user or self.learner)
        return self.client.post('/api/payments/checkout/',
                                {'response_id': (response or self.response).pk}, format='json')

    def event(self, payment, status='APPROVED', **tx):
        transaction = {'id': f'TX-{payment.pk}', 'status': status, 'amount_in_cents': payment.amount_in_cents,
                       'currency': 'COP', 'reference': payment.reference, 'payment_method_type': 'CARD', **tx}
        event = {'event': 'transaction.updated', 'data': {'transaction': transaction}, 'timestamp': 1700000000,
                 'sent_at': '2026-12-10T10:00:00.000Z',
                 'signature': {'properties': ['transaction.id', 'transaction.status', 'transaction.amount_in_cents']}}
        event['signature']['checksum'] = wompi.event_checksum(event, KEYS['WOMPI_EVENTS_SECRET'])
        return event

    def webhook(self, event):
        self.client.force_authenticate(None)
        return self.client.post('/api/payments/wompi/webhook/', event, format='json',
                                HTTP_X_EVENT_CHECKSUM=event['signature']['checksum'])

    def expire_reservation(self, response=None):
        PostResponse.objects.filter(pk=(response or self.response).pk).update(
            payment_due_at=timezone.now() - timedelta(minutes=1))


class CheckoutForReservationTests(ReservationPaymentBase):
    def test_checkout_returns_a_wompi_url_and_a_payment_without_session(self):
        r = self.checkout()
        self.assertEqual(r.status_code, 201)
        self.assertTrue(r.data['checkout_url'].startswith('https://checkout.wompi.co/'))
        payment = Payment.objects.get()
        self.assertEqual((payment.response_id, payment.session_id, payment.amount_in_cents), (self.response.pk, None, 2000000))

    def test_an_open_checkout_is_reused(self):
        self.assertEqual(self.checkout().data['reference'], self.checkout().data['reference'])
        self.assertEqual(Payment.objects.count(), 1)

    def test_only_the_learner_pays(self):
        r = self.checkout(user=self.tutor)
        self.assertEqual(r.status_code, 403)

    def test_expired_reservation_cannot_be_paid(self):
        self.expire_reservation()
        r = self.checkout()
        self.assertEqual((r.status_code, r.data['code']), (409, 'RESERVATION_EXPIRED'))
        self.assertFalse(Payment.objects.exists())

    def test_without_keys_the_checkout_is_refused(self):
        with override_settings(WOMPI_PRIVATE_KEY='', WOMPI_PUBLIC_KEY=''):
            r = self.checkout()
        self.assertEqual(r.status_code, 503)
        self.assertFalse(Payment.objects.exists())

    def test_request_checkout_is_for_the_learner_who_asked(self):
        start = testing.in_days(3, 12)
        request = tutoring_services.create_post(self.learner, {
            'type': 'REQUEST', 'subject': testing.subject(), 'title': 'Integrales', 'description': '',
            'modality': 'VIRTUAL', 'place': '', 'price': 15000, 'capacity': 1,
            'starts_at': start, 'ends_at': start + timedelta(hours=1)})
        chosen = tutoring_services.respond(self.tutor, request.pk, 'Puedo explicar integrales por partes con ejemplos.')
        tutoring_services.accept(self.learner, chosen.pk)
        self.assertEqual(self.checkout(user=self.tutor, response=chosen).status_code, 403)
        self.assertEqual(self.checkout(user=self.learner, response=chosen).status_code, 201)


class ApprovalTests(ReservationPaymentBase):
    def test_approval_confirms_the_seat_and_schedules_once(self):
        self.checkout()
        payment = Payment.objects.get()
        with mock.patch('tutoring.signals.session_scheduled.send') as scheduled:
            self.assertEqual(self.webhook(self.event(payment)).status_code, 200)
            self.assertEqual(self.webhook(self.event(payment)).status_code, 200)  # el mismo evento otra vez
        self.assertEqual(scheduled.call_count, 1)
        self.response.refresh_from_db()
        self.assertEqual(self.response.status, PostResponse.Status.ACCEPTED)
        payment.refresh_from_db()
        self.assertEqual((payment.status, payment.refund_status), ('APPROVED', 'NONE'))
        session = TutoringSession.objects.get()
        self.assertEqual(payment.session_id, session.pk)
        roles = sorted(p.role for p in session.participants.all())
        self.assertEqual(roles, sorted([SessionParticipant.Role.TUTOR, SessionParticipant.Role.LEARNER]))
        self.post.refresh_from_db()
        self.assertEqual(self.post.status, 'FULL')

    def test_declined_payment_releases_the_seat(self):
        self.checkout()
        payment = Payment.objects.get()
        self.webhook(self.event(payment, 'DECLINED'))
        self.response.refresh_from_db()
        self.assertEqual(self.response.status, PostResponse.Status.RELEASED)
        self.assertFalse(TutoringSession.objects.exists())
        # Con el cupo libre, la persona puede intentarlo otra vez.
        self.assertEqual(tutoring_services.respond(self.learner, self.post.pk, '').status,
                         PostResponse.Status.AWAITING_PAYMENT)

    def test_late_approval_after_the_seat_was_taken_is_refunded(self):
        self.checkout()
        payment = Payment.objects.get()
        self.expire_reservation()
        tutoring_services.release_expired_reservations()
        tutoring_services.respond(self.other, self.post.pk, '')  # otra persona toma el cupo liberado
        with mock.patch('payments.wompi.requests.post', return_value=ok_refund()) as refund, \
                self.captureOnCommitCallbacks(execute=True):
            self.webhook(self.event(payment))
        payment.refresh_from_db()
        self.assertEqual((payment.status, payment.refund_status), ('APPROVED', 'REFUNDED'))
        self.assertEqual(refund.call_count, 1)
        self.assertFalse(TutoringSession.objects.exists())

    def test_late_approval_is_confirmed_when_the_seat_is_still_free(self):
        self.checkout()
        payment = Payment.objects.get()
        self.expire_reservation()
        tutoring_services.release_expired_reservations()
        self.webhook(self.event(payment))
        self.response.refresh_from_db()
        self.assertEqual(self.response.status, PostResponse.Status.ACCEPTED)
        self.assertEqual(TutoringSession.objects.count(), 1)

    def test_payment_for_a_cancelled_class_is_refunded(self):
        self.checkout()
        payment = Payment.objects.get()
        tutoring_services.cancel_post(self.tutor, self.post.pk)
        with mock.patch('payments.wompi.requests.post', return_value=ok_refund()), \
                self.captureOnCommitCallbacks(execute=True):
            self.webhook(self.event(payment))
        payment.refresh_from_db()
        self.assertEqual(payment.refund_status, 'REFUNDED')
        self.assertFalse(TutoringSession.objects.exists())

    def test_open_request_is_confirmed_only_when_paid(self):
        start = testing.in_days(3, 12)
        request = tutoring_services.create_post(self.learner, {
            'type': 'REQUEST', 'subject': testing.subject(), 'title': 'Integrales', 'description': '',
            'modality': 'VIRTUAL', 'place': '', 'price': 15000, 'capacity': 1,
            'starts_at': start, 'ends_at': start + timedelta(hours=1)})
        chosen = tutoring_services.respond(self.tutor, request.pk, 'Puedo explicar integrales por partes con ejemplos.')
        other = tutoring_services.respond(self.tutor2, request.pk, 'Tengo ejercicios resueltos de integrales.')
        tutoring_services.accept(self.learner, chosen.pk)
        self.assertFalse(TutoringSession.objects.exists())
        self.client.force_authenticate(self.learner)
        r = self.client.post('/api/payments/checkout/', {'response_id': chosen.pk}, format='json')
        self.assertEqual(r.status_code, 201)
        self.webhook(self.event(Payment.objects.get(response=chosen)))
        chosen.refresh_from_db()
        other.refresh_from_db()
        request.refresh_from_db()
        self.assertEqual((chosen.status, other.status, request.status), ('ACCEPTED', 'REJECTED', 'FULL'))
        self.assertEqual(TutoringSession.objects.get().post_id, request.pk)


class MyReservationsTests(ReservationPaymentBase):
    def test_learner_sees_the_pending_payment_and_the_tutor_only_the_hold(self):
        self.checkout()
        self.client.force_authenticate(self.learner)
        mine = self.client.get('/api/payments/reservations/mine/').data
        self.assertEqual(len(mine), 1)
        self.assertEqual((mine[0]['my_role'], mine[0]['my_status'], mine[0]['price']), ('LEARNER', 'PENDING', 20000))
        self.assertEqual(mine[0]['post']['id'], str(self.post.pk))
        self.client.force_authenticate(self.tutor)
        theirs = self.client.get('/api/payments/reservations/mine/').data
        self.assertEqual((theirs[0]['my_role'], theirs[0]['my_status']), ('TUTOR', None))

    def test_outsiders_do_not_see_the_reservation(self):
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get('/api/payments/reservations/mine/').data, [])

    def test_the_reservation_leaves_the_list_once_paid(self):
        self.checkout()
        self.webhook(self.event(Payment.objects.get()))
        self.client.force_authenticate(self.learner)
        self.assertEqual(self.client.get('/api/payments/reservations/mine/').data, [])

    def test_confirm_return_reports_the_reservation_state(self):
        self.checkout()
        self.webhook(self.event(Payment.objects.get()))
        self.client.force_authenticate(self.learner)
        r = self.client.post('/api/payments/confirm/', {'response_id': self.response.pk}, format='json')
        self.assertEqual((r.status_code, r.data['my_status'], r.data['status']), (200, 'PAID', 'ACCEPTED'))

    def test_a_reservation_of_someone_else_cannot_be_confirmed(self):
        self.client.force_authenticate(self.other)
        r = self.client.post('/api/payments/confirm/', {'response_id': self.response.pk}, format='json')
        self.assertEqual(r.status_code, 403)

    def test_sync_command_releases_expired_reservations_and_checks_wompi(self):
        self.checkout()
        self.expire_reservation()
        Payment.objects.update(created_at=timezone.now() - timedelta(minutes=5))  # el comando espera 2 min por pago
        call_command('sync_pending_payments', verbosity=0)
        self.response.refresh_from_db()
        self.assertEqual(self.response.status, PostResponse.Status.RELEASED)
        self.assertTrue(self.wompi_get.called)  # el pago pendiente se consultó a Wompi
