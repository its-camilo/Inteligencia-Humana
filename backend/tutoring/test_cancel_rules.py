"""Quién puede cancelar una tutoría y cuándo (casos 1 y 5).

- Solo el tutor o quien publicó puede cancelar la tutoría entera. Un aprendiz de una clase con cupos solo
  entrega su cupo (`leave_offer`), y la tutoría sigue para los demás.
- No se cancela una tutoría que ya empezó, ni una publicación cuya clase ya empezó o terminó. Una clase
  terminada pasa a realizada antes de revisar.

Corre con: DB_ENGINE=sqlite python manage.py test tutoring.test_cancel_rules
"""
from datetime import timedelta

from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APITestCase

from config import testing
from config.errors import DomainError
from tutoring import scheduling, services
from tutoring.models import Post, PostResponse, SessionParticipant, TutoringSession


class CancelBase(APITestCase):
    def setUp(self):
        cache.clear()
        self.tutor = testing.tutor('tutor@unal.edu.co', name='Tutora Uno')
        self.ana = testing.account('ana@unal.edu.co', 'Ana Aprendiz')
        self.beto = testing.account('beto@unal.edu.co', 'Beto Aprendiz')
        # Clase grupal gratuita con tres cupos, con dos aprendices inscritos.
        self.post = testing.offer(self.tutor, capacity=3, price=0)
        services.respond(self.ana, self.post.pk, '')
        services.respond(self.beto, self.post.pk, '')
        self.session = self.post.sessions.get()

    def reload(self):
        return TutoringSession.objects.get(pk=self.session.pk)

    def in_progress(self):
        """La clase ya empezó y todavía no termina."""
        now = timezone.now()
        Post.objects.filter(pk=self.post.pk).update(starts_at=now - timedelta(minutes=10),
                                                    ends_at=now + timedelta(minutes=50))

    def ended(self):
        testing.move_to_past(self.session)


class GroupCancelPermissionTests(CancelBase):
    def test_learner_of_a_group_class_cannot_cancel_the_whole_session(self):
        with self.assertRaises(DomainError) as raised:
            services.cancel_session(self.ana, self.session.pk)
        self.assertEqual(raised.exception.http_status, 403)
        self.assertEqual(self.reload().status, TutoringSession.Status.SCHEDULED)
        self.assertTrue(self.session.participants.filter(account=self.beto).exists())

    def test_learner_gets_403_from_the_cancel_endpoint(self):
        self.client.force_authenticate(self.ana)
        r = self.client.post(f'/api/sessions/{self.session.pk}/cancel/')
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.reload().status, TutoringSession.Status.SCHEDULED)

    def test_learner_of_a_one_seat_class_can_still_cancel_it(self):
        """Sin clase grupal no cambia nada: la tutoría de una persona la puede cancelar cualquiera de las dos partes."""
        solo_post = testing.offer(self.tutor, capacity=1, price=0, days=4)
        services.respond(self.ana, solo_post.pk, '')
        solo = solo_post.sessions.get()
        services.cancel_session(self.ana, solo.pk)
        self.assertEqual(TutoringSession.objects.get(pk=solo.pk).status, TutoringSession.Status.CANCELLED)

    def test_tutor_can_cancel_the_whole_group_session(self):
        services.cancel_session(self.tutor, self.session.pk)
        self.assertEqual(self.reload().status, TutoringSession.Status.CANCELLED)

    def test_learner_who_gives_up_the_seat_keeps_the_session_for_others(self):
        scheduling.leave_offer(self.ana, self.post.pk)
        self.assertEqual(self.reload().status, TutoringSession.Status.SCHEDULED)
        self.assertFalse(self.session.participants.filter(account=self.ana).exists())
        self.assertTrue(self.session.participants.filter(account=self.beto).exists())

    def test_requester_of_a_direct_request_can_still_cancel(self):
        """En una solicitud, quien la pidió es el autor de la publicación: puede cancelar."""
        tutor = testing.tutor('tutor2@unal.edu.co', [self.post.subject], name='Tutor Dos',
                              slots=[(testing.in_days(5, 8), testing.in_days(5, 20))])
        request = services.create_direct_request(self.ana, tutor, {
            'subject': self.post.subject, 'title': 'Ayuda de cálculo', 'description': '', 'modality': 'VIRTUAL',
            'place': '', 'price': 0, 'capacity': 1, 'starts_at': testing.in_days(5, 15),
            'ends_at': testing.in_days(5, 16)})
        services.answer_direct_request(tutor, request.pk, True)
        session = request.sessions.get()
        services.cancel_session(self.ana, session.pk)
        self.assertEqual(TutoringSession.objects.get(pk=session.pk).status, TutoringSession.Status.CANCELLED)

    def test_outsider_is_forbidden(self):
        stranger = testing.account('x@unal.edu.co', 'Extraña')
        with self.assertRaises(DomainError) as raised:
            services.cancel_session(stranger, self.session.pk)
        self.assertEqual(raised.exception.http_status, 403)


class CancelAfterClassTests(CancelBase):
    def test_nobody_cancels_while_the_class_is_running(self):
        self.in_progress()
        with self.assertRaises(DomainError) as raised:
            services.cancel_session(self.tutor, self.session.pk)
        self.assertEqual(raised.exception.code, 'STATE')
        self.assertEqual(self.reload().status, TutoringSession.Status.SCHEDULED)

    def test_cancel_after_the_class_ended_turns_it_into_completed(self):
        self.ended()
        with self.assertRaises(DomainError) as raised:
            services.cancel_session(self.tutor, self.session.pk)
        self.assertEqual(raised.exception.code, 'STATE')
        s = self.reload()
        self.assertEqual((s.status, s.completion), ('COMPLETED', 'AUTO'))

    def test_learner_cancel_after_the_class_ended_is_completed_not_cancelled(self):
        self.ended()
        self.client.force_authenticate(self.ana)
        r = self.client.post(f'/api/sessions/{self.session.pk}/cancel/')
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.reload().status, TutoringSession.Status.COMPLETED)

    def test_withdrawing_the_post_after_the_class_ended_is_refused(self):
        self.ended()
        with self.assertRaises(DomainError) as raised:
            services.cancel_post(self.tutor, self.post.pk)
        self.assertEqual(raised.exception.code, 'STATE')
        self.assertEqual(self.reload().status, TutoringSession.Status.COMPLETED)
        self.post.refresh_from_db()
        self.assertNotEqual(self.post.status, Post.Status.CANCELLED)

    def test_withdrawing_the_post_while_the_class_is_running_is_refused(self):
        self.in_progress()
        with self.assertRaises(DomainError):
            services.cancel_post(self.tutor, self.post.pk)
        self.assertEqual(self.reload().status, TutoringSession.Status.SCHEDULED)
        self.post.refresh_from_db()
        self.assertNotEqual(self.post.status, Post.Status.CANCELLED)

    def test_withdrawing_a_future_post_still_cancels_its_session(self):
        services.cancel_post(self.tutor, self.post.pk)
        self.assertEqual(self.reload().status, TutoringSession.Status.CANCELLED)
        self.post.refresh_from_db()
        self.assertEqual(self.post.status, Post.Status.CANCELLED)

    def test_an_ended_session_is_completed_even_if_nobody_opens_the_agenda(self):
        self.ended()
        with self.assertRaises(DomainError):
            services.cancel_session(self.ana, self.session.pk)
        self.assertEqual(self.reload().status, TutoringSession.Status.COMPLETED)
        self.assertTrue(PostResponse.objects.filter(post=self.post, status=PostResponse.Status.ACCEPTED).exists())
        self.assertEqual(SessionParticipant.objects.filter(session=self.session).count(), 3)
