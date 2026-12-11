"""No se acepta una solicitud ni un horario nuevo cuya hora ya pasó (caso 4).

Rechazar sigue permitido: no agenda nada. Corre con: DB_ENGINE=sqlite python manage.py test tutoring.test_expired_answers
"""
from datetime import timedelta

from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APITestCase

from config import testing
from config.errors import DomainError
from tutoring import scheduling, services
from tutoring.models import Post, PostResponse, RescheduleProposal, TutoringSession


def move_post_to_past(post: Post) -> None:
    now = timezone.now()
    Post.objects.filter(pk=post.pk).update(starts_at=now - timedelta(hours=2), ends_at=now - timedelta(hours=1))


class ExpiredRequestTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.calc = testing.subject('Cálculo diferencial')
        self.ana = testing.account('ana@unal.edu.co', 'Ana Aprendiz')
        self.tutor = testing.tutor('tutor@unal.edu.co', [self.calc], name='Tutor Uno',
                                   slots=[(testing.in_days(4, 8), testing.in_days(4, 20))])
        self.request = services.create_post(self.ana, {
            'type': Post.Type.REQUEST, 'subject': self.calc, 'title': 'Solicitud de cálculo', 'description': '',
            'modality': Post.Modality.VIRTUAL, 'place': '', 'price': 0, 'capacity': 1,
            'starts_at': testing.in_days(4, 10), 'ends_at': testing.in_days(4, 11)})
        self.response = services.respond(self.tutor, self.request.pk,
                                         'Puedo ayudarte con cálculo diferencial y ejercicios')

    def test_choosing_a_tutor_for_an_expired_request_is_refused(self):
        move_post_to_past(self.request)
        with self.assertRaises(DomainError) as raised:
            services.accept(self.ana, self.response.pk)
        self.assertEqual(raised.exception.code, 'EXPIRED')
        self.response.refresh_from_db()
        self.assertEqual(self.response.status, PostResponse.Status.PENDING)
        self.assertFalse(TutoringSession.objects.filter(post=self.request).exists())

    def test_choosing_through_the_api_returns_expired(self):
        move_post_to_past(self.request)
        self.client.force_authenticate(self.ana)
        r = self.client.post(f'/api/responses/{self.response.pk}/accept/')
        self.assertEqual((r.status_code, r.data['code']), (400, 'EXPIRED'))

    def test_choosing_a_tutor_before_the_start_still_works(self):
        services.accept(self.ana, self.response.pk)
        self.response.refresh_from_db()
        self.assertEqual(self.response.status, PostResponse.Status.ACCEPTED)

    def test_accepting_an_expired_direct_request_is_refused_but_rejecting_is_not(self):
        direct = services.create_direct_request(self.ana, self.tutor, {
            'subject': self.calc, 'title': 'Pedido directo', 'description': '', 'modality': 'VIRTUAL', 'place': '',
            'price': 0, 'capacity': 1, 'starts_at': testing.in_days(4, 9), 'ends_at': testing.in_days(4, 10)})
        move_post_to_past(direct)
        with self.assertRaises(DomainError) as raised:
            services.answer_direct_request(self.tutor, direct.pk, True)
        self.assertEqual(raised.exception.code, 'EXPIRED')
        self.assertFalse(TutoringSession.objects.filter(post=direct).exists())
        services.answer_direct_request(self.tutor, direct.pk, False)
        direct.refresh_from_db()
        self.assertEqual(direct.status, Post.Status.DECLINED)


class ExpiredRescheduleTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.tutor = testing.tutor('tutor@unal.edu.co', name='Tutor Uno')
        self.learner = testing.account('aprendiz@unal.edu.co', 'Aprendiz Uno')
        self.session = testing.scheduled_session(self.tutor, self.learner, days=5, price=0)
        new_start = timezone.now() + timedelta(days=2)
        self.proposal = scheduling.propose_reschedule(self.learner, self.session.pk, new_start,
                                                      new_start + timedelta(hours=1))
        # El horario propuesto queda en el pasado mientras la respuesta todavía no llega.
        past_end = timezone.now() - timedelta(minutes=30)
        RescheduleProposal.objects.filter(pk=self.proposal.pk).update(
            new_starts_at=past_end - timedelta(hours=1), new_ends_at=past_end)
        self.original = (self.session.post.starts_at, self.session.post.ends_at)

    def test_accepting_a_reschedule_whose_new_time_passed_is_refused(self):
        with self.assertRaises(DomainError) as raised:
            scheduling.answer_reschedule(self.tutor, self.proposal.pk, True)
        self.assertEqual(raised.exception.code, 'EXPIRED')
        self.proposal.refresh_from_db()
        self.assertEqual(self.proposal.status, RescheduleProposal.Status.PENDING)
        self.session.post.refresh_from_db()
        self.assertEqual((self.session.post.starts_at, self.session.post.ends_at), self.original)

    def test_rejecting_an_expired_reschedule_is_allowed(self):
        scheduling.answer_reschedule(self.tutor, self.proposal.pk, False)
        self.proposal.refresh_from_db()
        self.assertEqual(self.proposal.status, RescheduleProposal.Status.REJECTED)

    def test_accepting_through_the_api_returns_expired(self):
        self.client.force_authenticate(self.tutor)
        r = self.client.post(f'/api/reschedules/{self.proposal.pk}/accept/')
        self.assertEqual((r.status_code, r.data['code']), (400, 'EXPIRED'))

    def test_a_future_reschedule_can_still_be_accepted(self):
        future = timezone.now() + timedelta(days=3)
        RescheduleProposal.objects.filter(pk=self.proposal.pk).update(
            new_starts_at=future, new_ends_at=future + timedelta(hours=1))
        scheduling.answer_reschedule(self.tutor, self.proposal.pk, True)
        self.session.post.refresh_from_db()
        self.assertEqual(self.session.post.starts_at, future)
