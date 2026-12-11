"""Datos legados con cupos apartados y tutorías sin pago: la migración que los libera y las guardas.

Desde que el cupo no se aparta, las reservas AWAITING_PAYMENT que quedaron de antes se liberan sin confirmar
(tutoring/migrations/0004_release_awaiting_payment.py). Las pruebas de migración usan el estado histórico
de la base para crear esas filas como estaban. Las guardas siguen protegiendo una tutoría programada sin pago.

Corre con: DB_ENGINE=sqlite python manage.py test payments.test_legacy_unpaid
"""
from datetime import timedelta
from importlib import import_module
from unittest import mock

from django.core.cache import cache
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from django.utils import timezone
from rest_framework.test import APITestCase

from config import testing
from payments import services as payment_services
from payments.models import Payment
from payments.tests import wompi_data
from tutoring.models import Post, PostResponse, SessionParticipant, TutoringSession

RELEASE = import_module('tutoring.migrations.0004_release_awaiting_payment')


class LegacyTestBase(APITestCase):
    def setUp(self):
        cache.clear()
        self.wompi_get = mock.patch('payments.wompi.requests.get', return_value=wompi_data([])).start()
        self.addCleanup(mock.patch.stopall)
        self.tutor = testing.tutor('yony@unal.edu.co', name='Yony Pérez')
        self.learner = testing.account('aprendiz@unal.edu.co', 'Aprendiz Uno')

    def as_user(self, user):
        self.client.force_authenticate(user)

    def agenda(self, user):
        self.as_user(user)
        return self.client.get('/api/sessions/mine/').data


def legacy_offer(tutor, learners, price=2000, capacity=None, days=3, hour=10):
    """Clase con cupos tomados antes del pago obligatorio: aprendices ACCEPTED y tutoría SCHEDULED, sin pagos."""
    post = testing.offer(tutor, days=days, hour=hour, price=price, capacity=capacity or len(learners))
    session = TutoringSession.objects.create(post=post)
    SessionParticipant.objects.create(session=session, account=tutor, role=SessionParticipant.Role.TUTOR)
    for learner in learners:
        PostResponse.objects.create(post=post, responder=learner, status=PostResponse.Status.ACCEPTED,
                                    responded_at=timezone.now())
        SessionParticipant.objects.create(session=session, account=learner, role=SessionParticipant.Role.LEARNER)
    if len(learners) >= post.capacity:
        Post.objects.filter(pk=post.pk).update(status=Post.Status.FULL)
    return session


def approve(session, learner):
    """Pago aprobado y vigente de este aprendiz en esta tutoría (como lo deja el webhook)."""
    return Payment.objects.create(session=session, payer=learner, reference=f'PAID-{session.pk}-{learner.pk}',
                                  amount_in_cents=session.post.price * 100, status=Payment.Status.APPROVED,
                                  refund_status=Payment.Refund.NONE, paid_at=timezone.now())


class PaymentRequiredGuardTests(LegacyTestBase):
    """Guardas de backend: aunque una tutoría sin pago siga programada, no da chat ni reprogramación."""

    def setUp(self):
        super().setUp()
        self.session = testing.scheduled_session(self.tutor, self.learner, price=2000, paid=False)

    def test_agenda_marks_the_unpaid_learner_session(self):
        [row] = self.agenda(self.learner)
        self.assertTrue(row['payment_required'])
        [tutor_row] = self.agenda(self.tutor)
        self.assertFalse(tutor_row['payment_required'])  # el tutor no paga: no se le oculta nada

    def test_chat_is_closed_for_the_unpaid_learner(self):
        self.as_user(self.learner)
        read = self.client.get(f'/api/sessions/{self.session.pk}/messages/')
        write = self.client.post(f'/api/sessions/{self.session.pk}/messages/', {'body': 'hola'}, format='json')
        self.assertEqual((read.status_code, read.data['code']), (409, 'PAYMENT_REQUIRED'))
        self.assertEqual((write.status_code, write.data['code']), (409, 'PAYMENT_REQUIRED'))
        self.assertFalse(self.session.messages.exists())

    def test_tutor_keeps_the_chat(self):
        self.as_user(self.tutor)
        self.assertEqual(self.client.get(f'/api/sessions/{self.session.pk}/messages/').status_code, 200)

    def test_reschedule_is_refused_for_the_unpaid_learner(self):
        self.as_user(self.learner)
        start = testing.in_days(5, 15)
        r = self.client.post(f'/api/sessions/{self.session.pk}/reschedule/',
                             {'starts_at': start.isoformat(), 'ends_at': (start + timedelta(hours=1)).isoformat()},
                             format='json')
        self.assertEqual((r.status_code, r.data['code']), (409, 'PAYMENT_REQUIRED'))
        self.assertFalse(self.session.reschedules.exists())

    def test_paid_learner_gets_everything_back(self):
        approve(self.session, self.learner)
        [row] = self.agenda(self.learner)
        self.assertFalse(row['payment_required'])
        self.as_user(self.learner)
        self.assertEqual(self.client.get(f'/api/sessions/{self.session.pk}/messages/').status_code, 200)

    def test_demo_learner_is_exempt(self):
        demo = testing.account('demo.aquintero@unal.edu.co', 'Demo Quintero')
        session = testing.scheduled_session(self.tutor, demo, days=6, price=2000, paid=False)
        [row] = self.agenda(demo)
        self.assertFalse(row['payment_required'])
        self.as_user(demo)
        self.assertEqual(self.client.get(f'/api/sessions/{session.pk}/messages/').status_code, 200)


class ReleaseLegacyHoldsMigrationTests(TransactionTestCase):
    """Corre la migración 0004 de verdad: retrocede la base a antes de 0004, crea las reservas como estaban,
    avanza y comprueba que se liberaron sin confirmarse y sin agendar nada.
    """
    BEFORE = [('tutoring', '0003_reservations_awaiting_payment'), ('payments', '0006_convert_unpaid_legacy_sessions')]

    def setUp(self):
        cache.clear()
        self.tutor = testing.tutor('tutora@unal.edu.co', name='Tutora Uno')
        self.learner = testing.account('aprendiz@unal.edu.co', 'Aprendiz Uno')
        self.offer = testing.offer(self.tutor, capacity=1, price=20000)
        self.request = Post.objects.create(
            author=self.learner, type=Post.Type.REQUEST, subject=testing.subject(), title='Integrales',
            description='', modality=Post.Modality.VIRTUAL, place='', price=20000, capacity=1,
            starts_at=testing.in_days(6), ends_at=testing.in_days(6, 11))
        executor = MigrationExecutor(connection)
        executor.migrate(self.BEFORE)  # deshace 0004 (y 0007): la base vuelve a como estaba con reservas
        self.hist = MigrationExecutor(connection).loader.project_state(self.BEFORE).apps

    def tearDown(self):
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())  # deja la base en la última migración

    def legacy_hold(self, post, responder):
        Response = self.hist.get_model('tutoring', 'PostResponse')
        return Response.objects.create(post_id=post.pk, responder_id=responder.pk, status='AWAITING_PAYMENT',
                                       payment_due_at=timezone.now() + timedelta(minutes=30),
                                       responded_at=timezone.now())

    def legacy_payment(self, response, reference, status='PENDING'):
        Payment_ = self.hist.get_model('payments', 'Payment')
        return Payment_.objects.create(response_id=response.pk, payer_id=self.learner.pk, reference=reference,
                                       amount_in_cents=2000000, status=status)

    def migrate_forward(self):
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(executor.loader.graph.leaf_nodes())

    def test_an_offer_hold_is_released_and_its_pending_payment_is_not_confirmed(self):
        hold = self.legacy_hold(self.offer, self.learner)
        self.legacy_payment(hold, 'LEG-OFFER')
        self.migrate_forward()

        hold = PostResponse.objects.get(pk=hold.pk)
        pending = Payment.objects.get(reference='LEG-OFFER')
        self.assertEqual(hold.status, PostResponse.Status.RELEASED)
        self.assertEqual((pending.response_id, pending.post_id, pending.session_id), (None, self.offer.pk, None))
        self.assertEqual(pending.status, Payment.Status.PENDING)  # la migración no confirma nada
        self.assertFalse(TutoringSession.objects.exists())

    def test_a_request_hold_goes_back_to_pending_and_keeps_its_payment(self):
        hold = self.legacy_hold(self.request, self.tutor)
        self.legacy_payment(hold, 'LEG-REQ')
        self.migrate_forward()

        hold = PostResponse.objects.get(pk=hold.pk)
        self.assertEqual(hold.status, PostResponse.Status.PENDING)
        self.assertFalse(hasattr(hold, 'payment_due_at'))  # el plazo de 30 min ya no existe
        self.assertEqual(Payment.objects.get(reference='LEG-REQ').response_id, hold.pk)
        self.assertFalse(TutoringSession.objects.exists())

    def test_a_payment_approved_after_the_release_follows_the_new_rules(self):
        hold = self.legacy_hold(self.offer, self.learner)
        self.legacy_payment(hold, 'LEG-LATE')
        self.migrate_forward()

        payment_services.apply_transaction_event({
            'id': 'TX-LATE', 'status': 'APPROVED', 'amount_in_cents': 2000000, 'currency': 'COP',
            'reference': 'LEG-LATE', 'payment_method_type': 'CARD'})

        payment = Payment.objects.get(reference='LEG-LATE')
        self.assertEqual(payment.refund_status, 'NONE')  # hay cupo: se confirma con la regla nueva
        self.assertIsNotNone(payment.session_id)
        self.assertTrue(PostResponse.objects.filter(post=self.offer, responder=self.learner,
                                                    status=PostResponse.Status.ACCEPTED).exists())
