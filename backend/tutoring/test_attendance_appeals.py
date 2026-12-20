"""Issue #93, punto 2: apelación de una marca «no asistió» (HU-21 / RF-34).

Qué se prueba:
- Quien recibió la marca la apela una sola vez, dentro de 7 días, con un texto de 10 a 300 caracteres.
- Quien no es la persona marcada, o una marca que dice «sí asistió», no se puede apelar.
- Conteo RF-34 con la apelación en revisión (no cuenta), mantenida (cuenta) y retirada (no cuenta).
- El administrador resuelve (mantener o retirar) con un motivo; no se puede resolver dos veces.
- Avisos en la app: a quien marcó al apelar; a ambas partes al resolver.

Corre con: DB_ENGINE=sqlite python manage.py test tutoring.test_attendance_appeals
"""
from datetime import timedelta

from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APITestCase

from accounts import services as account_services
from accounts.models import Account, AdminAuditLog
from config import testing
from config.errors import DomainError
from notifications.models import InAppNotification
from tutoring import attendance, services
from tutoring.models import AttendanceAppeal, AttendanceReport, TutoringSession

PASSWORD = 'una-clave-larga-y-unica-1'
GOOD_TEXT = 'Sí estuve en la clase, la cámara se cayó por un corte de luz.'


class AppealBase(APITestCase):
    def setUp(self):
        cache.clear()
        self.admin, _ = account_services.create_local_admin('admin', PASSWORD)
        self.tutor = testing.tutor('tutor.apelacion@unal.edu.co', name='Tutor Apelación')
        self.learner = testing.account('aprendiz.apelacion@unal.edu.co', 'Aprendiz Apelación')
        self.sessions = []
        for day in range(3, 6):  # tres tutorías distintas, todas recientes
            session = testing.scheduled_session(self.tutor, self.learner, days=day, hour=10, price=0)
            testing.move_to_past(session)
            self.sessions.append(TutoringSession.objects.get(pk=session.pk))

    def mark_absent(self, session, reporter=None, attendee=None):
        """La tutora (o quien se indique) dice que el aprendiz no asistió."""
        reporter = reporter or self.tutor
        attendee = attendee or self.learner
        return attendance.report_attendance(reporter, session.pk, attendee.pk, False)

    def mark_absent_all(self):
        return [self.mark_absent(s) for s in self.sessions]

    def appeal_api(self, user, report, text=GOOD_TEXT):
        self.client.force_authenticate(user)
        return self.client.post(f'/api/attendance/reports/{report.pk}/appeal/', {'text': text}, format='json')

    def resolve_api(self, appeal, decision, note='Revisado con el registro de la plataforma.'):
        self.client.force_authenticate(Account.objects.get(pk=self.admin.pk))
        return self.client.post(f'/api/admin/attendance-appeals/{appeal.pk}/resolve/',
                                {'decision': decision, 'note': note}, format='json')

    def inbox(self, account, kind):
        return InAppNotification.objects.filter(recipient=account, kind=kind)


class FilingTests(AppealBase):
    def test_the_attendee_can_appeal_once_and_the_reporter_is_told(self):
        report = self.mark_absent(self.sessions[0])
        self.assertEqual(self.appeal_api(self.learner, report).status_code, 201)
        appeal = AttendanceAppeal.objects.get(report=report)
        self.assertEqual((appeal.status, appeal.text), (AttendanceAppeal.Status.PENDING, GOOD_TEXT))
        self.assertEqual(self.inbox(self.tutor, InAppNotification.Kind.ATTENDANCE_APPEAL_FILED).count(), 1)
        self.assertFalse(self.inbox(self.learner, InAppNotification.Kind.ATTENDANCE_APPEAL_FILED).exists())

        again = self.appeal_api(self.learner, report, text='Otra vez, con más detalle para revisar.')
        self.assertEqual(again.status_code, 409)
        self.assertEqual(again.data['code'], 'DUPLICATE')
        self.assertEqual(AttendanceAppeal.objects.filter(report=report).count(), 1)

    def test_only_the_marked_person_can_appeal(self):
        report = self.mark_absent(self.sessions[0])
        self.assertEqual(self.appeal_api(self.tutor, report).status_code, 403)
        self.assertFalse(AttendanceAppeal.objects.exists())

    def test_a_mark_that_says_attended_has_nothing_to_appeal(self):
        report = attendance.report_attendance(self.tutor, self.sessions[0].pk, self.learner.pk, True)
        with self.assertRaises(DomainError) as ctx:
            attendance.appeal_absence(self.learner, report.pk, GOOD_TEXT)
        self.assertEqual(ctx.exception.code, 'INVALID')

    def test_the_window_is_seven_days_from_when_the_mark_was_made(self):
        report = self.mark_absent(self.sessions[0])
        AttendanceReport.objects.filter(pk=report.pk).update(created_at=timezone.now() - timedelta(days=6, hours=23))
        self.assertEqual(self.appeal_api(self.learner, report).status_code, 201)

        late = self.mark_absent(self.sessions[1])
        AttendanceReport.objects.filter(pk=late.pk).update(created_at=timezone.now() - timedelta(days=7, minutes=1))
        r = self.appeal_api(self.learner, late)
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.data['code'], 'APPEAL_CLOSED')
        self.assertFalse(AttendanceAppeal.objects.filter(report=late).exists())

    def test_the_text_must_say_something_short_but_real(self):
        report = self.mark_absent(self.sessions[0])
        for text in ('corto', '   ', 'x' * 301, None, 12345):
            self.assertEqual(self.appeal_api(self.learner, report, text=text).status_code, 400, text)
        self.assertFalse(AttendanceAppeal.objects.exists())

    def test_my_absence_appeals_in_the_session_view_show_what_i_can_do(self):
        report = self.mark_absent(self.sessions[0])
        self.client.force_authenticate(self.learner)
        row = self.client.get('/api/sessions/mine/').data
        session_row = next(s for s in row if s['id'] == str(self.sessions[0].pk))
        mine = session_row['my_absence_appeals']
        self.assertEqual(len(mine), 1)
        self.assertEqual((mine[0]['report_id'], mine[0]['appeal_status'], mine[0]['can_appeal']),
                         (str(report.pk), None, True))
        self.appeal_api(self.learner, report)
        session_row = next(s for s in self.client.get('/api/sessions/mine/').data if s['id'] == str(self.sessions[0].pk))
        self.assertEqual(session_row['my_absence_appeals'][0]['appeal_status'], 'PENDING')
        self.assertFalse(session_row['my_absence_appeals'][0]['can_appeal'])


class StandingTests(AppealBase):
    """RF-34: el conteo de inasistencias con la apelación en cada estado."""

    def test_three_absences_block_scheduling(self):
        self.mark_absent_all()
        self.assertEqual(attendance.standing(self.learner.pk)['absences'], 3)
        self.assertIsNotNone(attendance.schedule_blocker(self.learner))

    def test_an_appeal_in_review_does_not_count_while_it_is_pending(self):
        reports = self.mark_absent_all()
        self.appeal_api(self.learner, reports[0])
        standing = attendance.standing(self.learner.pk)
        self.assertEqual(standing['absences'], 2)
        self.assertIsNone(standing['blocked_until'])
        self.assertIsNone(attendance.schedule_blocker(self.learner))

    def test_an_upheld_appeal_counts_as_an_absence(self):
        reports = self.mark_absent_all()
        self.appeal_api(self.learner, reports[0])
        appeal = AttendanceAppeal.objects.get(report=reports[0])
        self.assertEqual(self.resolve_api(appeal, 'UPHOLD').status_code, 200)
        self.assertEqual(attendance.standing(self.learner.pk)['absences'], 3)
        self.assertIsNotNone(attendance.schedule_blocker(self.learner))

    def test_a_revoked_appeal_does_not_count(self):
        reports = self.mark_absent_all()
        self.appeal_api(self.learner, reports[0])
        appeal = AttendanceAppeal.objects.get(report=reports[0])
        self.assertEqual(self.resolve_api(appeal, 'REVOKE').status_code, 200)
        self.assertEqual(attendance.standing(self.learner.pk)['absences'], 2)
        self.assertIsNone(attendance.schedule_blocker(self.learner))

    def test_an_absence_under_appeal_or_revoked_does_not_block_reviewing_the_class(self):
        report = self.mark_absent(self.sessions[0])
        self.appeal_api(self.learner, report)
        self.assertFalse(attendance.was_absent(self.sessions[0].pk, self.learner.pk))  # en revisión: no cuenta
        self.resolve_api(AttendanceAppeal.objects.get(report=report), 'REVOKE')
        self.assertFalse(attendance.was_absent(self.sessions[0].pk, self.learner.pk))  # retirada: no cuenta

    def test_an_upheld_absence_still_blocks_the_review(self):
        report = self.mark_absent(self.sessions[0])
        self.appeal_api(self.learner, report)
        self.resolve_api(AttendanceAppeal.objects.get(report=report), 'UPHOLD')
        self.assertTrue(attendance.was_absent(self.sessions[0].pk, self.learner.pk))


class ResolutionTests(AppealBase):
    def setUp(self):
        super().setUp()
        self.report = self.mark_absent(self.sessions[0])
        self.appeal_api(self.learner, self.report)
        self.appeal = AttendanceAppeal.objects.get(report=self.report)

    def test_the_admin_sees_pending_appeals_and_resolves_them(self):
        self.client.force_authenticate(Account.objects.get(pk=self.admin.pk))
        rows = self.client.get('/api/admin/attendance-appeals/').data
        self.assertEqual([r['id'] for r in rows], [str(self.appeal.pk)])
        self.assertEqual(rows[0]['text'], GOOD_TEXT)
        self.assertEqual(rows[0]['attendee_name'], 'Aprendiz Apelación')

        r = self.resolve_api(self.appeal, 'REVOKE', note='El registro de la cámara lo confirma.')
        self.assertEqual(r.data['status'], 'REVOKED')
        self.assertEqual(self.client.get('/api/admin/attendance-appeals/').data, [])
        revoked = self.client.get('/api/admin/attendance-appeals/', {'status': 'REVOKED'}).data
        self.assertEqual(revoked[0]['resolution_note'], 'El registro de la cámara lo confirma.')

    def test_both_parties_are_told_the_decision(self):
        self.resolve_api(self.appeal, 'UPHOLD', note='No hay evidencia que cambie la marca.')
        for account in (self.tutor, self.learner):
            notice = self.inbox(account, InAppNotification.Kind.ATTENDANCE_APPEAL_RESOLVED).get()
            self.assertEqual(notice.title, 'La marca de inasistencia se mantiene')
            self.assertIn('No hay evidencia', notice.body)

    def test_a_revoked_mark_tells_both_parties_with_the_new_title(self):
        self.resolve_api(self.appeal, 'REVOKE')
        notice = self.inbox(self.learner, InAppNotification.Kind.ATTENDANCE_APPEAL_RESOLVED).get()
        self.assertEqual(notice.title, 'Se retiró la marca de inasistencia')

    def test_a_resolved_appeal_cannot_be_resolved_again(self):
        self.resolve_api(self.appeal, 'UPHOLD')
        r = self.resolve_api(self.appeal, 'REVOKE')
        self.assertEqual(r.status_code, 409)
        self.appeal.refresh_from_db()
        self.assertEqual(self.appeal.status, AttendanceAppeal.Status.UPHELD)

    def test_a_decision_needs_a_reason_and_a_valid_option(self):
        self.assertEqual(self.resolve_api(self.appeal, 'UPHOLD', note='no').status_code, 400)
        self.assertEqual(self.resolve_api(self.appeal, 'MAYBE').status_code, 400)
        self.appeal.refresh_from_db()
        self.assertEqual(self.appeal.status, AttendanceAppeal.Status.PENDING)

    def test_only_the_admin_can_see_and_resolve(self):
        self.client.force_authenticate(self.learner)
        self.assertEqual(self.client.get('/api/admin/attendance-appeals/').status_code, 403)
        self.assertEqual(self.resolve_api_as(self.learner, self.appeal, 'UPHOLD'), 403)

    def resolve_api_as(self, user, appeal, decision):
        self.client.force_authenticate(user)
        return self.client.post(f'/api/admin/attendance-appeals/{appeal.pk}/resolve/',
                                {'decision': decision, 'note': 'Intento sin permiso.'}, format='json').status_code

    def test_the_decision_is_audited(self):
        self.resolve_api(self.appeal, 'UPHOLD')
        log = AdminAuditLog.objects.get(action=AdminAuditLog.Action.ATTENDANCE_APPEAL_UPHELD)
        self.assertEqual(log.target_id, str(self.appeal.pk))
        self.assertEqual(log.actor_id, self.admin.pk)
