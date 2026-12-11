"""Punto 6: línea de tiempo por publicación para la administración local.

Correr con: DB_ENGINE=sqlite python manage.py test tutoring.test_timeline
"""
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APITestCase

from accounts.models import AdminAuditLog
from accounts.services import create_local_admin
from config import testing
from payments.models import Payment
from tutoring import services
from tutoring.models import Post, RescheduleProposal


class TimelineTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.admin, _ = create_local_admin('admin', 'una-clave-larga-y-unica-1')
        self.calc = testing.subject('Cálculo diferencial')
        self.tutor = testing.tutor('linea@unal.edu.co', [self.calc], name='Tutora Línea')
        self.learner = testing.account('alumna@unal.edu.co', 'Alumna Línea')
        # Una tutoría con precio: su publicación tiene la postulación del aprendiz, el pago y la tutoría.
        self.session = testing.scheduled_session(self.tutor, self.learner, days=3, price=25000)
        self.post = Post.objects.get(pk=self.session.post_id)
        Post.objects.filter(pk=self.post.pk).update(title='Integrales por partes')
        self.post.refresh_from_db()
        self.client.force_authenticate(self.admin)

    def timeline(self, **params):
        return self.client.get('/api/admin/timeline/', params)

    def kinds(self, data):
        return [e['kind'] for e in data['events']]

    def test_only_the_local_admin_can_read_it(self):
        self.assertEqual(self.timeline(post_id=self.post.pk).status_code, 200)
        self.client.force_authenticate(self.learner)
        self.assertEqual(self.timeline(post_id=self.post.pk).status_code, 403)
        self.client.force_authenticate(None)
        self.assertEqual(self.timeline(post_id=self.post.pk).status_code, 401)

    def test_needs_a_post_or_a_session(self):
        r = self.timeline()
        self.assertEqual((r.status_code, r.data['code']), (400, 'INVALID'))

    def test_post_timeline_has_publication_response_and_payment(self):
        data = self.timeline(post_id=self.post.pk).data
        self.assertEqual(data['post']['title'], 'Integrales por partes')
        kinds = self.kinds(data)
        for kind in ('PUBLICACION', 'POSTULACION', 'PAGO', 'TUTORIA'):
            self.assertIn(kind, kinds)
        labels = [e['label'] for e in data['events']]
        self.assertIn('Pago aprobado', labels)
        self.assertIn('Tomó un cupo', labels)

    def test_events_are_in_time_order(self):
        events = self.timeline(post_id=self.post.pk).data['events']
        dated = [e['at'] for e in events if e['at']]
        self.assertEqual(dated, sorted(dated))

    def test_session_id_resolves_to_the_same_post(self):
        by_post = self.timeline(post_id=self.post.pk).data
        by_session = self.timeline(session_id=self.session.pk).data
        self.assertEqual(by_post['post']['id'], by_session['post']['id'])
        self.assertEqual(len(by_post['events']), len(by_session['events']))

    def test_cancellation_and_reschedule_show_with_dates(self):
        proposal = RescheduleProposal.objects.create(
            session=self.session, proposed_by=self.learner,
            new_starts_at=testing.in_days(5), new_ends_at=testing.in_days(5, 12))
        proposal.status, proposal.responded_at = RescheduleProposal.Status.REJECTED, timezone.now()
        proposal.save()
        services.cancel_session(self.learner, self.session.pk)
        data = self.timeline(post_id=self.post.pk).data
        cancel = next(e for e in data['events'] if e['label'] == 'Tutoría cancelada')
        self.assertIsNotNone(cancel['at'])
        self.assertEqual(cancel['kind'], 'CANCELACION')
        self.assertIn('Nuevo horario rechazado', [e['label'] for e in data['events']])

    def test_withdrawn_post_shows_its_cancellation_date(self):
        services.cancel_post(self.tutor, self.post.pk)
        data = self.timeline(post_id=self.post.pk).data
        withdrawn = next(e for e in data['events'] if e['label'] == 'Publicación retirada por su autor')
        self.assertIsNotNone(withdrawn['at'])

    def test_admin_actions_on_payments_come_from_the_audit_log_with_the_admin(self):
        payment = Payment.objects.get(session=self.session)
        payment.refund_status, payment.refunded_at = Payment.Refund.REFUNDED, timezone.now()
        payment.save()
        AdminAuditLog.objects.create(actor=self.admin, actor_label='Administración (admin)', action='REFUND_MARKED',
                                     target_type='payment', target_id=str(payment.pk), target_label='ref',
                                     detail='25000 COP')
        events = self.timeline(post_id=self.post.pk).data['events']
        refunds = [e for e in events if e['kind'] in ('REEMBOLSO', 'ADMIN')]
        self.assertEqual(len(refunds), 1)  # una sola línea: la de auditoría, con quién lo hizo
        self.assertEqual(refunds[0]['actor'], 'Administración (admin)')

    def test_post_search_finds_recent_posts_by_text(self):
        r = self.client.get('/api/admin/timeline/posts/', {'text': 'integrales'})
        self.assertEqual(r.status_code, 200)
        self.assertEqual([x['id'] for x in r.data], [str(self.post.pk)])
        self.assertEqual(self.client.get('/api/admin/timeline/posts/', {'text': 'nada'}).data, [])

    def test_regular_users_cannot_search_posts(self):
        self.client.force_authenticate(self.tutor)
        self.assertEqual(self.client.get('/api/admin/timeline/posts/').status_code, 403)
