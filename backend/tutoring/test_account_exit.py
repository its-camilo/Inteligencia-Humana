"""Issue #93, puntos 1 y 3: cuenta desactivada y tutor rechazado con tutorías futuras.

Qué se prueba:
- Las tutorías futuras de la cuenta que sale se cancelan (como tutor o como aprendiz).
- La otra parte recibe aviso en la app y por correo; la cuenta que sale no recibe nada.
- Los pagos de esas tutorías quedan «por reembolsar» (manual asistido); nada se devuelve solo.
- Lo que ya empezó, lo realizado y las solicitudes de pago al tutor no se tocan.
- Las publicaciones abiertas de la cuenta que sale se retiran; las solicitudes directas que esperaban a
  un tutor desactivado se declinan y avisan.
- La auditoría registra la acción y los conteos. La respuesta de la API dice cuántas tutorías se cancelaron.

Corre con: DB_ENGINE=sqlite python manage.py test tutoring.test_account_exit
"""
from datetime import timedelta
from unittest import mock

from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APITestCase

from accounts import services as account_services
from accounts.models import Account, AdminAuditLog
from config import testing
from notifications.models import InAppNotification, Notification
from payments.models import Payment, PayoutRequest
from tutoring import services
from tutoring.models import Post, PostResponse, SessionParticipant, TutoringSession

PASSWORD = 'una-clave-larga-y-unica-1'


class ExitBase(APITestCase):
    def setUp(self):
        cache.clear()
        self.admin, _ = account_services.create_local_admin('admin', PASSWORD)
        self.tutor = testing.tutor('tutora@unal.edu.co', name='Tutora Uno')
        self.learner = testing.account('ana@unal.edu.co', 'Ana Pérez')
        self.other_learner = testing.account('carla@unal.edu.co', 'Carla Ruiz')
        self.other_tutor = testing.tutor('beto@unal.edu.co', name='Beto Gómez')
        # Tutorías futuras y pagadas en las que la tutora enseña a Ana y a Carla.
        self.s_ana = testing.scheduled_session(self.tutor, self.learner, days=3, hour=10, price=20000, paid=True)
        self.s_carla = testing.scheduled_session(self.tutor, self.other_learner, days=4, hour=10, price=20000, paid=True)

    def as_admin(self):
        self.client.force_authenticate(Account.objects.get(pk=self.admin.pk))

    def toggle(self, account, active, reason='Motivo de prueba'):
        self.as_admin()
        return self.client.post(f'/api/admin/accounts/{account.pk}/active/',
                               {'active': active, 'reason': reason}, format='json')

    def reject(self, tutor, reason='Perfil incompleto, falta la presentación'):
        self.as_admin()
        return self.client.post(f'/api/admin/tutors/{tutor.pk}/reject/', {'reason': reason}, format='json')

    def cancelled(self, session):
        return TutoringSession.objects.get(pk=session.pk).status == TutoringSession.Status.CANCELLED

    def cancel_notices(self, account):
        return Notification.objects.filter(recipient=account, kind=Notification.Kind.CANCELLED)

    def inbox_cancels(self, account):
        return InAppNotification.objects.filter(recipient=account, kind=InAppNotification.Kind.SESSION_CANCELLED)


class DeactivationTests(ExitBase):
    def test_future_sessions_where_the_account_teaches_are_cancelled(self):
        self.assertEqual(self.toggle(self.tutor, False).status_code, 200)
        self.assertTrue(self.cancelled(self.s_ana))
        self.assertTrue(self.cancelled(self.s_carla))
        self.assertFalse(Account.objects.get(pk=self.tutor.pk).is_active)

    def test_future_sessions_where_the_account_learns_are_cancelled(self):
        self.assertEqual(self.toggle(self.learner, False).status_code, 200)
        self.assertTrue(self.cancelled(self.s_ana))
        self.assertFalse(self.cancelled(self.s_carla))  # la sesión de Carla no es de Ana

    def test_the_other_party_gets_an_in_app_and_email_notice_and_the_account_gets_none(self):
        self.toggle(self.tutor, False)
        for learner in (self.learner, self.other_learner):
            self.assertEqual(self.inbox_cancels(learner).count(), 1)
            self.assertEqual(self.cancel_notices(learner).count(), 1)
        notice = self.inbox_cancels(self.learner).get()
        self.assertIn('su cuenta fue desactivada', notice.body)
        self.assertFalse(self.inbox_cancels(self.tutor).exists())
        self.assertFalse(self.cancel_notices(self.tutor).exists())

    def test_paid_sessions_leave_their_payment_for_manual_refund_and_nothing_is_refunded_automatically(self):
        with mock.patch('payments.wompi.requests.post') as wompi_refund:
            self.toggle(self.tutor, False)
        wompi_refund.assert_not_called()
        payment = Payment.objects.get(session=self.s_ana)
        self.assertEqual((payment.status, payment.refund_status), (Payment.Status.APPROVED, Payment.Refund.PENDING))
        self.assertEqual(Payment.objects.get(session=self.s_carla).refund_status, Payment.Refund.PENDING)

    def test_sessions_already_in_progress_are_not_touched(self):
        Post.objects.filter(pk=self.s_ana.post_id).update(starts_at=timezone.now() - timedelta(minutes=10),
                                                         ends_at=timezone.now() + timedelta(minutes=50))
        self.toggle(self.tutor, False)
        self.assertFalse(self.cancelled(self.s_ana))

    def test_completed_sessions_and_their_payout_requests_stay_as_they_were(self):
        TutoringSession.objects.filter(pk=self.s_ana.pk).update(status=TutoringSession.Status.COMPLETED,
                                                                completion=TutoringSession.Completion.AUTO)
        payout = PayoutRequest.objects.create(session=self.s_ana, tutor=self.tutor, summary='Práctica resumida',
                                              amount=20000, status=PayoutRequest.Status.IN_REVIEW)
        self.toggle(self.tutor, False)
        self.assertEqual(TutoringSession.objects.get(pk=self.s_ana.pk).status, TutoringSession.Status.COMPLETED)
        self.assertTrue(PayoutRequest.objects.filter(pk=payout.pk, status=PayoutRequest.Status.IN_REVIEW).exists())

    def test_open_offers_of_the_account_are_withdrawn_so_nobody_can_join_them(self):
        offer = testing.offer(self.other_tutor, days=5, price=0)
        self.toggle(self.other_tutor, False)
        offer.refresh_from_db()
        self.assertEqual(offer.status, Post.Status.CANCELLED)

    def test_direct_requests_waiting_for_the_account_are_declined_and_the_requester_is_told(self):
        start = testing.in_days(6, 11)
        request = Post.objects.create(
            author=self.learner, target_tutor=self.other_tutor, type=Post.Type.REQUEST,
            subject=testing.subject(), title='Pido ayuda', description='', modality=Post.Modality.VIRTUAL,
            place='', price=0, capacity=1, starts_at=start, ends_at=start + timedelta(hours=1))
        self.toggle(self.other_tutor, False)
        request.refresh_from_db()
        self.assertEqual(request.status, Post.Status.DECLINED)
        self.assertTrue(PostResponse.objects.filter(post=request, responder=self.other_tutor,
                                                    status=PostResponse.Status.REJECTED).exists())
        self.assertTrue(InAppNotification.objects.filter(recipient=self.learner,
                                                         kind=InAppNotification.Kind.REQUEST_DECLINED).exists())

    def test_audit_records_the_deactivation_and_what_was_cancelled(self):
        self.toggle(self.tutor, False, reason='Cuenta duplicada')
        log = AdminAuditLog.objects.get(action=AdminAuditLog.Action.FUTURE_SESSIONS_CANCELLED)
        self.assertEqual(log.target_id, str(self.tutor.pk))
        self.assertIn('Tutorías canceladas: 2', log.detail)
        self.assertIn('Pagos por reembolsar manualmente: 2', log.detail)
        self.assertTrue(AdminAuditLog.objects.filter(action=AdminAuditLog.Action.ACCOUNT_DEACTIVATED,
                                                     target_id=str(self.tutor.pk), detail='Cuenta duplicada').exists())

    def test_the_response_says_how_many_sessions_were_cancelled(self):
        self.assertEqual(self.toggle(self.tutor, False).data['cancelled_sessions'], 2)

    def test_an_account_with_nothing_scheduled_is_deactivated_without_a_session_audit(self):
        lonely = testing.account('solo@unal.edu.co', 'Solo Uno')
        self.assertEqual(self.toggle(lonely, False).data['cancelled_sessions'], 0)
        self.assertFalse(AdminAuditLog.objects.filter(action=AdminAuditLog.Action.FUTURE_SESSIONS_CANCELLED,
                                                      target_id=str(lonely.pk)).exists())

    def test_reactivating_does_not_bring_the_cancelled_sessions_back(self):
        self.toggle(self.tutor, False)
        self.toggle(self.tutor, True)
        self.assertTrue(self.cancelled(self.s_ana))
        self.assertTrue(Account.objects.get(pk=self.tutor.pk).is_active)


class TutorRejectionTests(ExitBase):
    def test_rejection_cancels_the_future_sessions_where_the_tutor_teaches(self):
        self.assertEqual(self.reject(self.tutor).status_code, 200)
        self.assertTrue(self.cancelled(self.s_ana))
        self.assertTrue(self.cancelled(self.s_carla))

    def test_the_tutors_own_sessions_as_a_learner_are_kept(self):
        as_learner = testing.scheduled_session(self.other_tutor, self.tutor, days=5, hour=9, price=0)
        self.reject(self.tutor)
        self.assertFalse(self.cancelled(as_learner))

    def test_the_offers_stay_hidden_not_cancelled_so_they_come_back_on_reapproval(self):
        offer = testing.offer(self.tutor, days=7, price=0)
        self.reject(self.tutor)
        offer.refresh_from_db()
        self.assertEqual(offer.status, Post.Status.OPEN)

    def test_paid_sessions_go_to_manual_refund_and_the_learners_are_told(self):
        with mock.patch('payments.wompi.requests.post') as wompi_refund:
            self.reject(self.tutor)
        wompi_refund.assert_not_called()
        self.assertEqual(Payment.objects.get(session=self.s_ana).refund_status, Payment.Refund.PENDING)
        self.assertEqual(self.inbox_cancels(self.learner).count(), 1)
        self.assertEqual(self.cancel_notices(self.learner).count(), 1)
        self.assertIn('ya no está habilitado como tutor', self.inbox_cancels(self.learner).get().body)
        self.assertFalse(self.inbox_cancels(self.tutor).exists())

    def test_audit_records_the_rejection_and_the_cancellations(self):
        self.reject(self.tutor, reason='Perfil incompleto, falta la presentación')
        self.assertTrue(AdminAuditLog.objects.filter(action=AdminAuditLog.Action.TUTOR_REJECTED,
                                                     target_id=str(self.tutor.pk)).exists())
        log = AdminAuditLog.objects.get(action=AdminAuditLog.Action.FUTURE_SESSIONS_CANCELLED)
        self.assertIn('Tutorías canceladas: 2', log.detail)

    def test_response_says_how_many_sessions_were_cancelled(self):
        self.assertEqual(self.reject(self.tutor).data['cancelled_sessions'], 2)

    def test_a_rejection_without_future_sessions_cancels_nothing(self):
        self.assertEqual(self.reject(self.other_tutor).data['cancelled_sessions'], 0)
        self.assertFalse(AdminAuditLog.objects.filter(action=AdminAuditLog.Action.FUTURE_SESSIONS_CANCELLED).exists())

    def test_a_refused_reason_changes_nothing(self):
        self.assertEqual(self.reject(self.tutor, reason='no').status_code, 400)
        self.assertTrue(TutoringSession.objects.filter(pk=self.s_ana.pk, status=TutoringSession.Status.SCHEDULED).exists())
        self.assertTrue(SessionParticipant.objects.filter(session=self.s_ana, account=self.tutor).exists())
