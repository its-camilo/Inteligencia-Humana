"""Correo de confirmación inmediata de inscripción: contenido, precio y cuándo sale (o no sale).

Casos: inscripción gratuita, pago aprobado (un solo correo aunque el webhook se repita), pago pendiente o
rechazado, postulación sin aceptar, lista de espera y promoción desde la lista. Ninguna prueba toca Gmail:
el envío se simula con FakeSender.
Corre con: DB_ENGINE=sqlite python manage.py test notifications.test_confirmation_email
"""
from django.core.cache import cache
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from config import testing
from notifications import messages, services
from notifications.models import Notification
from payments.test_reservations import SeatPaymentBase
from tutoring import scheduling
from tutoring import services as tutoring_services
from tutoring.models import Post

from .tests import FakeSender

K, S = Notification.Kind, Notification.Status
APP = dict(APP_URL='https://app.example', GMAIL_SENDER='tutorias@example.com', GMAIL_CLIENT_ID='cid',
           GMAIL_CLIENT_SECRET='csecret', GMAIL_REFRESH_TOKEN='rtoken')


def confirmations(recipient, post=None):
    qs = Notification.objects.filter(kind=K.CONFIRMATION, recipient=recipient)
    return qs.filter(session__post=post) if post else qs


def render_row(row):
    return messages.render(Notification.objects.select_related('session__post__subject', 'recipient').get(pk=row.pk))


class FreeEnrollmentTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.tutor = testing.tutor('tutora@unal.edu.co', name='Tutora Uno')
        self.learner = testing.account('aprendiz@unal.edu.co', 'Aprendiz Uno')
        self.post = testing.offer(self.tutor, days=3, hour=15, capacity=2)

    def test_a_free_seat_queues_one_confirmation_for_the_learner(self):
        tutoring_services.respond(self.learner, self.post.pk, '')
        self.assertEqual(confirmations(self.learner, self.post).count(), 1)

    def test_the_confirmation_says_title_tutor_time_modality_price_and_links_to_my_classes(self):
        tutoring_services.respond(self.learner, self.post.pk, '')
        with override_settings(**APP):
            subject, body, html = render_row(confirmations(self.learner, self.post).get())
        self.assertEqual(subject, 'Tutoría agendada: Clase de prueba')
        self.assertIn('Tutoría: Clase de prueba', body)
        self.assertIn('Con: Tutora Uno', body)
        self.assertIn(f'Cuándo: {messages.when(self.post.starts_at, self.post.ends_at)}', body)
        self.assertIn('Modalidad: virtual', body)
        self.assertIn('Precio: gratuita', body)
        self.assertIn('https://app.example/mis-tutorias', body)
        self.assertIn('Precio', html)
        self.assertIn('gratuita', html)
        self.assertIn('https://app.example/mis-tutorias', html)

    def test_the_outbox_sends_the_free_confirmation_once(self):
        tutoring_services.respond(self.learner, self.post.pk, '')
        sender = FakeSender()
        with override_settings(**APP):
            first = services.deliver_due(now=timezone.now(), sender=sender)
            services.deliver_due(now=timezone.now(), sender=sender)
        self.assertEqual([to for to, *_ in sender.sent].count('aprendiz@unal.edu.co'), 1)
        self.assertGreaterEqual(first.sent, 1)

    def test_a_repeated_action_does_not_queue_a_second_confirmation(self):
        tutoring_services.respond(self.learner, self.post.pk, '')
        session_id = confirmations(self.learner, self.post).get().session_id
        services.notify_scheduled(session_id, [self.learner.pk, self.tutor.pk])
        self.assertEqual(confirmations(self.learner, self.post).count(), 1)

    def test_the_waitlist_does_not_send_anything(self):
        full = testing.offer(self.tutor, days=5, hour=9, capacity=1)
        tutoring_services.respond(testing.account('duena@unal.edu.co'), full.pk, '')
        scheduling.join_waitlist(self.learner, full.pk)
        self.assertFalse(Notification.objects.filter(recipient=self.learner).exists())

    def test_promotion_from_the_waitlist_sends_the_confirmation_once(self):
        first = testing.account('primera@unal.edu.co')
        full = testing.offer(self.tutor, days=5, hour=9, capacity=1)
        tutoring_services.respond(first, full.pk, '')
        scheduling.join_waitlist(self.learner, full.pk)
        self.assertFalse(confirmations(self.learner).exists())
        scheduling.leave_offer(first, full.pk)  # libera el cupo y promueve a quien espera
        self.assertEqual(confirmations(self.learner, full).count(), 1)


class PaidEnrollmentTests(SeatPaymentBase):
    def approve_one_payment(self):
        self.checkout_offer()
        payment = self.only_payment(post=self.post)
        self.approve(payment)
        return payment

    def test_an_approved_payment_queues_one_confirmation_that_shows_the_price(self):
        self.approve_one_payment()
        row = confirmations(self.learner, self.post).get()
        with override_settings(**APP):
            _, body, _ = render_row(row)
        self.assertEqual(row.status, S.PENDING)
        self.assertIn('Precio: $20.000 COP', body)

    def test_a_repeated_approval_webhook_still_queues_one_confirmation(self):
        payment = self.approve_one_payment()
        self.approve(payment)
        self.approve(payment)
        self.assertEqual(confirmations(self.learner, self.post).count(), 1)

    def test_a_pending_payment_queues_nothing(self):
        self.checkout_offer()
        self.assertFalse(Notification.objects.filter(recipient=self.learner).exists())

    def test_a_declined_payment_queues_nothing(self):
        self.checkout_offer()
        self.decline(self.only_payment(post=self.post))
        self.assertFalse(Notification.objects.filter(recipient=self.learner).exists())


class PendingRequestTests(SeatPaymentBase):
    def test_a_postulation_that_is_not_accepted_queues_nothing(self):
        start = testing.in_days(6, 14)
        request = tutoring_services.create_post(self.learner, {
            'type': Post.Type.REQUEST, 'subject': testing.subject(), 'title': 'Necesito ayuda', 'description': '',
            'modality': Post.Modality.VIRTUAL, 'place': '', 'price': 0, 'capacity': 1,
            'starts_at': start, 'ends_at': start.replace(hour=15)})
        tutoring_services.respond(self.tutor, request.pk, 'Puedo ayudarte con eso, llevo dos años enseñando.')
        self.assertFalse(Notification.objects.filter(session__post=request).exists())
