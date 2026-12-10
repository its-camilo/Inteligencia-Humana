"""Tutorías programadas sin pago: la captura de Mis tutorías, la conversión del legado y las guardas.

Caso de la captura: una tutoría futura, con precio (2000 COP), agendada a un aprendiz real que nunca pagó.
Antes salía como "Programada" con calendario, chat y reprogramación. Ahora debe quedar solo como
"Esperando pago", con un plazo de 30 min y el botón Pagar.

Las tutorías "legadas" se crean aquí directo con el ORM, como las dejaba el código anterior al commit
"Pago obligatorio para confirmar el cupo". Los servicios actuales ya no las pueden crear.

Corre con: DB_ENGINE=sqlite python manage.py test payments.test_legacy_unpaid
"""
import importlib
from datetime import timedelta
from unittest import mock

from django.apps import apps as django_apps
from django.core.cache import cache
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from config import testing
from payments import services as payment_services
from payments import wompi
from payments.models import Payment
from payments.tests import KEYS, wompi_data
from tutoring import services as tutoring_services
from tutoring.demo_data import CAMILO_SEED_TITLES
from tutoring.models import Post, PostResponse, SessionParticipant, TutoringSession

MIGRATION = importlib.import_module('payments.migrations.0006_convert_unpaid_legacy_sessions')
HOLD = timedelta(minutes=30)


def convert(now=None) -> int:
    return MIGRATION.convert_unpaid_sessions(django_apps, now=now)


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


def legacy_request(tutor, learner, price=2000, days=3, hour=10, title='Ayuda con integrales'):
    """Solicitud directa aceptada antes del pago obligatorio: la tutoría la pidió `learner` a `tutor`."""
    start = testing.in_days(days, hour)
    post = Post.objects.create(author=learner, target_tutor=tutor, type=Post.Type.REQUEST,
                               subject=testing.subject(), title=title, description='',
                               modality=Post.Modality.VIRTUAL, place='', price=price, capacity=1,
                               starts_at=start, ends_at=start + timedelta(hours=1), status=Post.Status.FULL)
    session = TutoringSession.objects.create(post=post)
    PostResponse.objects.create(post=post, responder=tutor, status=PostResponse.Status.ACCEPTED,
                                responded_at=timezone.now())
    SessionParticipant.objects.create(session=session, account=tutor, role=SessionParticipant.Role.TUTOR)
    SessionParticipant.objects.create(session=session, account=learner, role=SessionParticipant.Role.LEARNER)
    return session


def approve(session, learner):
    """Pago aprobado y vigente de este aprendiz en esta tutoría (como lo deja el webhook)."""
    return Payment.objects.create(session=session, payer=learner, reference=f'PAID-{session.pk}-{learner.pk}',
                                  amount_in_cents=session.post.price * 100, status=Payment.Status.APPROVED,
                                  refund_status=Payment.Refund.NONE, paid_at=timezone.now())


@override_settings(**KEYS)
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

    def reservations(self, user):
        self.as_user(user)
        return self.client.get('/api/payments/reservations/mine/').data


class CapturedCaseTests(LegacyTestBase):
    """Reproduce la captura: tutoría futura de 2000 COP sin pagar que sale como programada."""

    def test_captured_session_shows_calendar_chat_and_reschedule_before_the_fix(self):
        session = legacy_offer(self.tutor, [self.learner], price=2000)
        [row] = self.agenda(self.learner)
        self.assertEqual((row['id'], row['status'], row['post']['price']), (str(session.pk), 'SCHEDULED', 2000))
        # El aprendiz sin pago no puede usar nada de la tutoría: el backend lo marca para que el front lo oculte.
        self.assertTrue(row['payment_required'])

    def test_converted_captured_session_is_only_a_reservation_waiting_for_payment(self):
        session = legacy_offer(self.tutor, [self.learner], price=2000)
        started = timezone.now()
        self.assertEqual(convert(), 1)
        finished = timezone.now()

        self.assertEqual(self.agenda(self.learner), [])  # ya no sale como programada
        [reservation] = self.reservations(self.learner)
        self.assertEqual((reservation['status'], reservation['my_role'], reservation['my_status']),
                         ('AWAITING_PAYMENT', 'LEARNER', 'NOT_PAID'))
        self.assertEqual(reservation['price'], 2000)
        due = reservation['payment_due_at']  # datetime: la respuesta aún no pasó por el renderizador JSON
        self.assertTrue(started + HOLD <= due <= finished + HOLD)  # 30 min desde la conversión

        session.refresh_from_db()
        self.assertEqual(session.status, TutoringSession.Status.CANCELLED)
        self.assertFalse(session.participants.exists())  # la tutoría y sus participantes se liberan
        self.assertEqual(PostResponse.objects.get(post=session.post, responder=self.learner).status,
                         PostResponse.Status.AWAITING_PAYMENT)
        session.post.refresh_from_db()
        self.assertEqual(session.post.status, Post.Status.OPEN)

    def test_converted_session_gives_no_chat(self):
        session = legacy_offer(self.tutor, [self.learner], price=2000)
        convert()
        self.as_user(self.learner)
        self.assertEqual(self.client.get(f'/api/sessions/{session.pk}/messages/').status_code, 403)

    def test_pay_the_reservation_and_the_session_is_scheduled_again(self):
        session = legacy_offer(self.tutor, [self.learner], price=2000)
        convert()
        [reservation] = self.reservations(self.learner)
        self.as_user(self.learner)
        r = self.client.post('/api/payments/checkout/', {'response_id': reservation['id']}, format='json')
        self.assertEqual(r.status_code, 201)
        self.assertTrue(r.data['checkout_url'].startswith('https://checkout.wompi.co/'))

        payment = Payment.objects.get(response_id=reservation['id'])
        payment_services.apply_transaction_event({
            'id': 'TX-1', 'status': 'APPROVED', 'amount_in_cents': payment.amount_in_cents, 'currency': 'COP',
            'reference': payment.reference, 'payment_method_type': 'CARD'})

        # Al pagar se agenda una tutoría nueva para la publicación (la convertida quedó cancelada y vacía).
        scheduled = session.post.sessions.get(status=TutoringSession.Status.SCHEDULED)
        [row] = self.agenda(self.learner)
        self.assertEqual((row['id'], row['status'], row['payment_required']), (str(scheduled.pk), 'SCHEDULED', False))
        self.assertEqual(self.reservations(self.learner), [])

    def test_unpaid_reservation_expires_and_frees_the_seat(self):
        session = legacy_offer(self.tutor, [self.learner], price=2000)
        convert()
        PostResponse.objects.filter(post=session.post, responder=self.learner).update(
            payment_due_at=timezone.now() - timedelta(minutes=1))
        self.assertEqual(self.reservations(self.learner), [])  # vence como cualquier otra reserva
        self.assertEqual(PostResponse.objects.get(post=session.post, responder=self.learner).status,
                         PostResponse.Status.RELEASED)

        other = testing.account('otra@unal.edu.co', 'Otra Persona')
        taken = tutoring_services.respond(other, session.post.pk, '')
        self.assertEqual(taken.status, PostResponse.Status.AWAITING_PAYMENT)


class LegacyConversionEdgeTests(LegacyTestBase):
    def test_running_twice_changes_nothing(self):
        legacy_offer(self.tutor, [self.learner], price=2000)
        self.assertEqual(convert(), 1)
        before = list(PostResponse.objects.values_list('pk', 'status', 'payment_due_at'))
        self.assertEqual(convert(now=timezone.now() + timedelta(minutes=5)), 0)
        self.assertEqual(list(PostResponse.objects.values_list('pk', 'status', 'payment_due_at')), before)

    def test_group_offer_keeps_the_learner_who_paid(self):
        paid = testing.account('pagó@unal.edu.co', 'Quien Pagó')
        unpaid = testing.account('no@unal.edu.co', 'Quien No Pagó')
        session = legacy_offer(self.tutor, [paid, unpaid], price=2000, capacity=2)
        approve(session, paid)

        self.assertEqual(convert(), 1)

        session.refresh_from_db()
        self.assertEqual(session.status, TutoringSession.Status.SCHEDULED)
        self.assertEqual(set(session.participants.values_list('account_id', flat=True)),
                         {self.tutor.pk, paid.pk})
        self.assertEqual(PostResponse.objects.get(post=session.post, responder=unpaid).status,
                         PostResponse.Status.AWAITING_PAYMENT)
        self.assertEqual(PostResponse.objects.get(post=session.post, responder=paid).status,
                         PostResponse.Status.ACCEPTED)
        self.assertEqual([r['status'] for r in self.agenda(paid)], ['SCHEDULED'])
        self.assertEqual([r['status'] for r in self.reservations(unpaid)], ['AWAITING_PAYMENT'])

    def test_group_offer_where_nobody_paid_cancels_the_session(self):
        a = testing.account('a@unal.edu.co', 'Ana Uno')
        b = testing.account('b@unal.edu.co', 'Beto Dos')
        session = legacy_offer(self.tutor, [a, b], price=2000, capacity=2)
        self.assertEqual(convert(), 2)
        session.refresh_from_db()
        self.assertEqual(session.status, TutoringSession.Status.CANCELLED)
        self.assertFalse(session.participants.exists())
        self.assertEqual(PostResponse.objects.filter(post=session.post, status=PostResponse.Status.AWAITING_PAYMENT)
                         .count(), 2)

    def test_open_request_converts_the_chosen_tutor_and_keeps_the_author_as_payer(self):
        session = legacy_request(self.tutor, self.learner, price=2000)
        self.assertEqual(convert(), 1)
        session.refresh_from_db()
        self.assertEqual(session.status, TutoringSession.Status.CANCELLED)
        [reservation] = self.reservations(self.learner)  # quien pidió la tutoría es quien paga
        self.assertEqual((reservation['my_role'], reservation['status']), ('LEARNER', 'AWAITING_PAYMENT'))
        self.assertEqual(PostResponse.objects.get(post=session.post, responder=self.tutor).status,
                         PostResponse.Status.AWAITING_PAYMENT)

    def test_pending_wompi_payment_moves_to_the_reservation(self):
        session = legacy_offer(self.tutor, [self.learner], price=2000)
        pending = Payment.objects.create(session=session, payer=self.learner, reference='PEND-1',
                                         amount_in_cents=200000, status=Payment.Status.PENDING)
        convert()
        pending.refresh_from_db()
        self.assertIsNone(pending.session_id)
        self.assertIsNotNone(pending.response_id)
        # Si Wompi aprueba ese pago después, confirma la reserva (no queda un cobro suelto).
        payment_services.apply_transaction_event({
            'id': 'TX-9', 'status': 'APPROVED', 'amount_in_cents': 200000, 'currency': 'COP',
            'reference': 'PEND-1', 'payment_method_type': 'CARD'})
        scheduled = session.post.sessions.get(status=TutoringSession.Status.SCHEDULED)
        self.assertTrue(scheduled.participants.filter(account=self.learner).exists())

    def test_demo_synthetic_past_finished_and_free_data_is_not_touched(self):
        demo_learner = testing.account('demo.lbenitez@unal.edu.co', 'Demo Learner')
        demo_session = legacy_offer(self.tutor, [demo_learner], price=2000)
        demo_author = testing.tutor('demo.valeria@unal.edu.co', name='Demo Tutora')
        demo_post_session = legacy_offer(demo_author, [self.learner], price=2000)
        camilo = testing.tutor('clagosm@unal.edu.co', name='Camilo')
        seeded = legacy_offer(camilo, [self.learner], price=2000)
        Post.objects.filter(pk=seeded.post_id).update(title=CAMILO_SEED_TITLES[0])
        past = legacy_offer(self.tutor, [testing.account('pasado@unal.edu.co', 'Pasado')], price=2000)
        testing.move_to_past(past)
        completed = legacy_offer(self.tutor, [testing.account('hecha@unal.edu.co', 'Hecha')], price=2000)
        TutoringSession.objects.filter(pk=completed.pk).update(status=TutoringSession.Status.COMPLETED)
        cancelled = legacy_offer(self.tutor, [testing.account('cancel@unal.edu.co', 'Cancelada')], price=2000)
        TutoringSession.objects.filter(pk=cancelled.pk).update(status=TutoringSession.Status.CANCELLED)
        free = legacy_offer(self.tutor, [testing.account('gratis@unal.edu.co', 'Gratis')], price=0)

        self.assertEqual(convert(), 0)

        for s in (demo_session, demo_post_session, seeded, past, completed, cancelled, free):
            s.refresh_from_db()
        self.assertEqual(demo_session.status, 'SCHEDULED')
        self.assertEqual(demo_post_session.status, 'SCHEDULED')
        self.assertEqual(seeded.status, 'SCHEDULED')
        self.assertEqual(completed.status, 'COMPLETED')
        self.assertEqual(cancelled.status, 'CANCELLED')
        self.assertEqual(free.status, 'SCHEDULED')
        self.assertEqual(past.status, 'SCHEDULED')
        self.assertEqual(demo_session.participants.count(), 2)
        self.assertFalse(PostResponse.objects.filter(status=PostResponse.Status.AWAITING_PAYMENT).exists())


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


class MigrationRunTests(TransactionTestCase):
    """Corre la migración como `migrate`: vuelve a 0005, crea la tutoría legada y aplica 0006."""

    def test_migrate_converts_the_legacy_session(self):
        tutor = testing.tutor('yony2@unal.edu.co', name='Yony Pérez')
        learner = testing.account('aprendiz2@unal.edu.co', 'Aprendiz Dos')
        session = legacy_offer(tutor, [learner], price=2000)

        executor = MigrationExecutor(connection)
        executor.migrate([('payments', '0005_payment_reservation')])
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate([('payments', '0006_convert_unpaid_legacy_sessions')])

        session.refresh_from_db()
        self.assertEqual(session.status, TutoringSession.Status.CANCELLED)
        self.assertFalse(session.participants.exists())
        self.assertEqual(PostResponse.objects.get(post=session.post, responder=learner).status,
                         PostResponse.Status.AWAITING_PAYMENT)
