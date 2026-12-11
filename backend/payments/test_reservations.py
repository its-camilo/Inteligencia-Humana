"""Cobro de cupos sin apartado: el checkout no agenda nada, y solo un pago aprobado confirma el cupo.

Casos: abandono de Wompi (vuelve al estado inicial), reintento, aprobación con cupo y aprobación sin cupo
(queda por reembolsar y no se confirma). También oferta, solicitud abierta y solicitud directa, y precio 0.
Las respuestas de Wompi se simulan; ninguna prueba toca la red.
Corre con: python manage.py test payments.test_reservations
"""
from unittest import mock

from django.core.cache import cache
from django.test import override_settings

from config import testing
from notifications.models import Notification
from payments.models import Payment
from payments.tests import KEYS, PaymentBase, wompi_data
from tutoring import services as tutoring_services
from tutoring.models import Post, PostResponse, SessionParticipant, TutoringSession


@override_settings(**KEYS)
class SeatPaymentBase(PaymentBase):
    def setUp(self):
        cache.clear()
        self.wompi_get = mock.patch('payments.wompi.requests.get', return_value=wompi_data([])).start()
        self.addCleanup(mock.patch.stopall)
        self.tutor = testing.tutor('tutora@unal.edu.co', name='Tutora Uno')
        self.learner = testing.account('aprendiz@unal.edu.co', 'Aprendiz Uno')
        self.other = testing.account('otro@unal.edu.co', 'Otro Aprendiz')
        self.post = testing.offer(self.tutor, capacity=1, price=20000)

    def checkout_offer(self, user=None, post=None):
        self.client.force_authenticate(user or self.learner)
        return self.client.post('/api/payments/checkout/', {'post_id': (post or self.post).pk}, format='json')

    def status(self, user=None, post=None):
        self.client.force_authenticate(user or self.learner)
        return self.client.get(f'/api/payments/posts/{(post or self.post).pk}/').data['my_status']

    def approve(self, payment):
        return self.webhook(self.event(payment))

    def decline(self, payment):
        return self.webhook(self.event(payment, status='DECLINED'))

    def only_payment(self, **filters):
        return Payment.objects.filter(**filters).latest('id')


class AbandonAndRetryTests(SeatPaymentBase):
    def test_checkout_creates_a_payment_and_no_seat_no_session_no_response(self):
        r = self.checkout_offer()
        self.assertEqual(r.status_code, 201)
        self.assertTrue(r.data['checkout_url'].startswith('https://checkout.wompi.co/'))
        payment = Payment.objects.get()
        self.assertEqual((payment.post_id, payment.response_id, payment.session_id, payment.amount_in_cents),
                         (self.post.pk, None, None, 2000000))
        self.assertFalse(PostResponse.objects.exists())
        self.assertFalse(TutoringSession.objects.exists())
        self.assertEqual(tutoring_services.seats_taken(self.post), 0)

    def test_abandoning_wompi_returns_to_the_initial_state(self):
        self.checkout_offer()
        # Quien abandona no hace ninguna llamada más. Su estado es el inicial: sin pago confirmado ni respuesta.
        self.assertEqual(self.status(), 'NOT_PAID')
        self.assertFalse(PostResponse.objects.filter(responder=self.learner).exists())
        self.assertFalse(Notification.objects.filter(recipient=self.learner).exists())

    def test_the_seat_stays_open_for_everyone_while_a_payment_is_pending(self):
        self.checkout_offer()
        self.assertEqual(self.checkout_offer(user=self.other).status_code, 201)  # no hay cupo apartado que lo impida
        self.assertEqual(tutoring_services.seats_taken(self.post), 0)

    def test_retrying_after_abandon_works_and_creates_no_seat(self):
        self.checkout_offer()
        r = self.checkout_offer()  # vuelve a intentarlo
        self.assertEqual(r.status_code, 201)
        self.assertEqual(Payment.objects.count(), 1)  # reutiliza el intento abierto
        self.assertFalse(PostResponse.objects.exists())

    def test_declined_payment_then_retry_confirms_the_seat(self):
        self.checkout_offer()
        self.decline(self.only_payment(post=self.post))
        self.assertEqual(self.status(), 'DECLINED')
        self.assertFalse(PostResponse.objects.exists())
        self.assertEqual(self.checkout_offer().status_code, 201)
        self.approve(self.only_payment(post=self.post, status='PENDING'))
        self.assertEqual(self.status(), 'PAID')

    def test_taking_a_priced_offer_without_paying_is_refused(self):
        self.client.force_authenticate(self.learner)
        r = self.client.post(f'/api/posts/{self.post.pk}/responses/', {'message': ''}, format='json')
        self.assertEqual((r.status_code, r.data['code']), (409, 'PAYMENT_REQUIRED'))
        self.assertFalse(PostResponse.objects.exists())

    def test_without_wompi_keys_the_checkout_is_refused_and_nothing_is_created(self):
        with override_settings(WOMPI_PUBLIC_KEY='', WOMPI_PRIVATE_KEY=''):
            r = self.checkout_offer()
        self.assertEqual(r.status_code, 503)
        self.assertFalse(Payment.objects.exists())

    def test_the_author_cannot_pay_for_their_own_class(self):
        r = self.checkout_offer(user=self.tutor)
        self.assertNotEqual(r.status_code, 201)
        self.assertFalse(Payment.objects.exists())


class ApprovalTests(SeatPaymentBase):
    def test_approval_with_capacity_confirms_the_seat_and_schedules_once(self):
        self.checkout_offer()
        payment = self.only_payment(post=self.post)
        self.assertEqual(self.approve(payment).status_code, 200)
        self.approve(payment)  # el webhook puede repetirse: no agenda dos veces

        payment.refresh_from_db()
        response = PostResponse.objects.get(responder=self.learner, post=self.post)
        session = self.post.sessions.get()
        self.assertEqual((payment.status, payment.refund_status, payment.response_id, payment.session_id),
                         ('APPROVED', 'NONE', response.pk, session.pk))
        self.assertEqual(response.status, PostResponse.Status.ACCEPTED)
        self.assertEqual(SessionParticipant.objects.filter(session=session, role='LEARNER').count(), 1)
        self.assertTrue(Notification.objects.filter(session=session, recipient=self.learner).exists())
        self.assertEqual(self.status(), 'PAID')

    def test_approval_without_capacity_leaves_the_refund_for_the_admin_and_confirms_nothing(self):
        self.checkout_offer(user=self.learner)
        self.checkout_offer(user=self.other)
        self.approve(self.only_payment(post=self.post, payer=self.other))  # ocupa el único cupo
        late = self.only_payment(post=self.post, payer=self.learner)
        with mock.patch('payments.wompi.requests.post') as refund:
            self.approve(late)
        refund.assert_not_called()  # ningún evento llama a Wompi para devolver

        late.refresh_from_db()
        self.assertEqual((late.status, late.refund_status, late.session_id), ('APPROVED', 'PENDING', None))
        self.assertIsNone(late.response_id)
        self.assertFalse(PostResponse.objects.filter(responder=self.learner).exists())
        self.assertEqual(tutoring_services.seats_taken(self.post), 1)
        self.assertEqual(self.status(), 'REFUND_PENDING')

    def test_approval_when_the_learner_has_an_overlapping_class_waits_for_the_admin(self):
        self.checkout_offer()
        payment = self.only_payment(post=self.post)
        other_post = testing.offer(testing.tutor('otra@unal.edu.co', name='Otra Tutora'), capacity=1, price=0)
        tutoring_services.respond(self.learner, other_post.pk, '')  # después del pago: ya tiene otra clase a esa hora
        self.approve(payment)
        payment.refresh_from_db()
        self.assertEqual((payment.status, payment.refund_status, payment.session_id), ('APPROVED', 'PENDING', None))
        self.assertEqual(self.status(), 'REFUND_PENDING')

    def test_approval_for_a_cancelled_class_waits_for_the_admin(self):
        self.checkout_offer()
        payment = self.only_payment(post=self.post)
        tutoring_services.cancel_post(self.tutor, self.post.pk)
        self.approve(payment)
        payment.refresh_from_db()
        self.assertEqual((payment.refund_status, payment.session_id), ('PENDING', None))
        self.assertFalse(PostResponse.objects.filter(responder=self.learner).exists())

    def test_a_free_offer_is_confirmed_without_any_payment(self):
        free = testing.offer(self.tutor, capacity=1, price=0)
        self.client.force_authenticate(self.learner)
        r = self.client.post(f'/api/posts/{free.pk}/responses/', {'message': ''}, format='json')
        self.assertEqual(r.status_code, 201)
        self.assertEqual(PostResponse.objects.get(post=free).status, PostResponse.Status.ACCEPTED)
        self.assertTrue(TutoringSession.objects.filter(post=free, status='SCHEDULED').exists())
        self.assertFalse(Payment.objects.exists())


class RequestPaymentTests(SeatPaymentBase):
    def setUp(self):
        super().setUp()
        self.request = Post.objects.create(
            author=self.learner, type=Post.Type.REQUEST, subject=testing.subject(), title='Integrales',
            description='', modality=Post.Modality.VIRTUAL, place='', price=20000, capacity=1,
            starts_at=testing.in_days(4), ends_at=testing.in_days(4, 11))
        self.tutor_response = tutoring_services.respond(
            self.tutor, self.request.pk, 'Explico integrales con ejercicios cortos y resueltos paso a paso.')

    def checkout_request(self, user=None, response=None):
        self.client.force_authenticate(user or self.learner)
        return self.client.post('/api/payments/checkout/', {'response_id': (response or self.tutor_response).pk},
                                format='json')

    def test_open_request_choice_is_only_confirmed_when_paid(self):
        other_tutor = testing.tutor('tutor2@unal.edu.co', name='Tutor Dos')
        other = tutoring_services.respond(other_tutor, self.request.pk,
                                          'Tengo experiencia con cálculo y doy clases desde hace dos años.')
        self.assertEqual(self.checkout_request().status_code, 201)
        self.tutor_response.refresh_from_db()
        self.assertEqual(self.tutor_response.status, PostResponse.Status.PENDING)  # elegir no cambia nada aún
        self.assertFalse(TutoringSession.objects.exists())

        self.approve(self.only_payment(response=self.tutor_response))
        self.tutor_response.refresh_from_db()
        other.refresh_from_db()
        self.assertEqual((self.tutor_response.status, other.status),
                         (PostResponse.Status.ACCEPTED, PostResponse.Status.REJECTED))
        self.assertEqual(self.request.sessions.get().participants.count(), 2)

    def test_direct_request_acceptance_waits_for_payment(self):
        direct = testing.in_days(5)
        direct_post = Post.objects.create(
            author=self.learner, target_tutor=self.tutor, type=Post.Type.REQUEST, subject=testing.subject(),
            title='Directa', description='', modality=Post.Modality.VIRTUAL, place='', price=20000, capacity=1,
            starts_at=direct, ends_at=testing.in_days(5, 11))
        self.client.force_authenticate(self.tutor)
        self.client.post(f'/api/posts/{direct_post.pk}/answer/', {'accept': True}, format='json')
        accepted = PostResponse.objects.get(post=direct_post)
        self.assertEqual(accepted.status, PostResponse.Status.PENDING)  # aceptó, pero no hay tutoría todavía
        self.assertFalse(TutoringSession.objects.filter(post=direct_post).exists())

        self.assertEqual(self.checkout_request(response=accepted).status_code, 201)
        self.approve(self.only_payment(response=accepted))
        accepted.refresh_from_db()
        direct_post.refresh_from_db()
        self.assertEqual((accepted.status, direct_post.status), (PostResponse.Status.ACCEPTED, Post.Status.FULL))

    def test_only_the_person_who_asked_pays_a_request(self):
        self.assertEqual(self.checkout_request(user=self.tutor).status_code, 403)
        self.assertFalse(Payment.objects.exists())

    def test_choosing_a_priced_request_over_the_api_asks_for_payment(self):
        self.client.force_authenticate(self.learner)
        r = self.client.post(f'/api/responses/{self.tutor_response.pk}/accept/', {}, format='json')
        self.assertEqual((r.status_code, r.data['code']), (409, 'PAYMENT_REQUIRED'))
        self.tutor_response.refresh_from_db()
        self.assertEqual(self.tutor_response.status, PostResponse.Status.PENDING)


class StatusContractTests(SeatPaymentBase):
    def test_status_is_not_paid_and_has_no_session_before_any_payment(self):
        self.client.force_authenticate(self.learner)
        data = self.client.get(f'/api/payments/posts/{self.post.pk}/').data
        self.assertEqual((data['my_status'], data['session_id']), ('NOT_PAID', None))

    def test_the_reservations_endpoint_is_gone(self):
        self.client.force_authenticate(self.learner)
        self.assertEqual(self.client.get('/api/payments/reservations/mine/').status_code, 404)

    def test_confirm_return_reports_the_seat_state_of_a_post(self):
        self.checkout_offer()
        self.approve(self.only_payment(post=self.post))
        self.client.force_authenticate(self.learner)
        data = self.client.post('/api/payments/confirm/', {'post_id': self.post.pk}, format='json').data
        self.assertEqual(data['my_status'], 'PAID')
        self.assertIsNotNone(data['session_id'])
