"""Clase retirada: entregar un cupo o promover la lista de espera no la resucita ni agenda a nadie (caso 2).

Corre con: DB_ENGINE=sqlite python manage.py test tutoring.test_cancelled_class_waitlist
"""
from django.core.cache import cache
from rest_framework.test import APITestCase

from config import testing
from tutoring import scheduling, services
from tutoring.models import Post, PostResponse, SessionParticipant, TutoringSession, WaitlistEntry


class CancelledClassWaitlistTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.tutor = testing.tutor('tutor@unal.edu.co', name='Tutora Uno')
        self.ana = testing.account('ana@unal.edu.co', 'Ana Aprendiz')
        self.beto = testing.account('beto@unal.edu.co', 'Beto Espera')
        self.carla = testing.account('carla@unal.edu.co', 'Carla Espera')
        # Clase de un cupo, gratis: Ana lo toma y Beto y Carla quedan en la fila.
        self.post = testing.offer(self.tutor, capacity=1, price=0)
        services.respond(self.ana, self.post.pk, '')
        scheduling.join_waitlist(self.beto, self.post.pk)
        scheduling.join_waitlist(self.carla, self.post.pk)
        services.cancel_post(self.tutor, self.post.pk)
        self.post.refresh_from_db()
        self.assertEqual(self.post.status, Post.Status.CANCELLED)

    def assert_nothing_was_scheduled(self):
        self.post.refresh_from_db()
        self.assertEqual(self.post.status, Post.Status.CANCELLED)
        self.assertFalse(PostResponse.objects.filter(post=self.post, responder__in=[self.beto, self.carla],
                                                     status=PostResponse.Status.ACCEPTED).exists())
        self.assertFalse(SessionParticipant.objects.filter(session__post=self.post,
                                                           account__in=[self.beto, self.carla]).exists())
        self.assertFalse(TutoringSession.objects.filter(post=self.post, status=TutoringSession.Status.SCHEDULED).exists())
        self.assertEqual(WaitlistEntry.objects.filter(post=self.post, status=WaitlistEntry.Status.WAITING).count(), 2)

    def test_giving_up_a_seat_on_a_cancelled_class_does_not_promote_anyone(self):
        scheduling.leave_offer(self.ana, self.post.pk)
        self.assert_nothing_was_scheduled()
        self.assertEqual(PostResponse.objects.get(post=self.post, responder=self.ana).status,
                         PostResponse.Status.WITHDRAWN)

    def test_promoting_the_waitlist_of_a_cancelled_class_returns_nothing(self):
        self.assertEqual(scheduling.promote_waitlist(self.post), [])
        self.assert_nothing_was_scheduled()

    def test_giving_up_a_seat_through_the_api_does_not_reopen_the_class(self):
        self.client.force_authenticate(self.ana)
        r = self.client.post(f'/api/posts/{self.post.pk}/leave/')
        self.assertEqual(r.status_code, 204)
        self.assert_nothing_was_scheduled()

    def test_a_cancelled_class_with_a_free_seat_stays_cancelled(self):
        """Clase de dos cupos con uno libre: al retirarla, entregar el cupo no la vuelve a abrir."""
        post = testing.offer(self.tutor, capacity=2, price=0, days=4)
        services.respond(self.ana, post.pk, '')
        services.cancel_post(self.tutor, post.pk)
        scheduling.leave_offer(self.ana, post.pk)
        post.refresh_from_db()
        self.assertEqual(post.status, Post.Status.CANCELLED)

    def test_a_full_open_class_still_promotes_the_first_in_line(self):
        """Control: en una clase que no está retirada, sí se promueve a la primera persona de la fila."""
        post = testing.offer(self.tutor, capacity=1, price=0, days=4)
        services.respond(self.ana, post.pk, '')
        scheduling.join_waitlist(self.beto, post.pk)
        scheduling.leave_offer(self.ana, post.pk)
        self.assertTrue(PostResponse.objects.filter(post=post, responder=self.beto,
                                                    status=PostResponse.Status.ACCEPTED).exists())
        post.refresh_from_db()
        self.assertEqual(post.status, Post.Status.FULL)
