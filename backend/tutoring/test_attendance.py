"""HU-21 (confirmación de asistencia) y RF-34 (bloqueo por inasistencias repetidas). Reglas en attendance.py.

Corre con: python manage.py test tutoring.test_attendance
"""
from datetime import timedelta

from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APITestCase

from config import testing
from config.errors import DomainError
from tutoring import attendance, services
from tutoring.models import AttendanceReport, Post, TutoringSession


class AttendanceBase(APITestCase):
    def setUp(self):
        cache.clear()
        self.tutor = testing.tutor('tutora@unal.edu.co', name='Tutora Uno')
        self.learner = testing.account('aprendiz@unal.edu.co', 'Aprendiz Uno')
        self.session = testing.scheduled_session(self.tutor, self.learner, price=0)

    def started(self, session=None):
        """La tutoría empezó hace 10 minutos y termina en 50."""
        now = timezone.now()
        Post.objects.filter(pk=(session or self.session).post_id).update(
            starts_at=now - timedelta(minutes=10), ends_at=now + timedelta(minutes=50))

    def report(self, who, about, attended=True, session=None):
        self.client.force_authenticate(who)
        return self.client.post(f'/api/sessions/{(session or self.session).pk}/attendance/',
                                {'account_id': about.pk, 'attended': attended}, format='json')

    def reload(self):
        return TutoringSession.objects.get(pk=self.session.pk)


class ReportTests(AttendanceBase):
    def test_learner_says_the_tutor_came_and_it_is_recorded(self):
        self.started()
        res = self.report(self.learner, self.tutor, True)
        self.assertEqual(res.status_code, 204)
        row = AttendanceReport.objects.get()
        self.assertEqual((row.reporter_id, row.attendee_id, row.attended), (self.learner.pk, self.tutor.pk, True))

    def test_tutor_can_say_the_learner_did_not_come(self):
        self.started()
        self.assertEqual(self.report(self.tutor, self.learner, False).status_code, 204)
        self.assertFalse(AttendanceReport.objects.get().attended)

    def test_both_saying_the_other_came_closes_the_session_as_confirmed(self):
        self.started()
        self.report(self.learner, self.tutor, True)
        self.assertEqual(self.reload().status, 'SCHEDULED')  # falta el tutor
        self.report(self.tutor, self.learner, True)
        s = self.reload()
        self.assertEqual((s.status, s.completion), ('COMPLETED', 'CONFIRMED'))

    def test_saying_someone_did_not_come_does_not_confirm_the_session(self):
        self.started()
        self.report(self.learner, self.tutor, False)
        self.report(self.tutor, self.learner, True)
        self.assertEqual(self.reload().status, 'SCHEDULED')

    def test_cannot_answer_twice(self):
        self.started()
        self.report(self.learner, self.tutor, True)
        res = self.report(self.learner, self.tutor, False)
        self.assertEqual(res.status_code, 409)
        self.assertEqual(res.json()['code'], 'DUPLICATE')
        self.assertTrue(AttendanceReport.objects.get().attended)  # la primera respuesta no cambia

    def test_cannot_answer_before_the_session_starts(self):
        res = self.report(self.learner, self.tutor, True)
        self.assertEqual((res.status_code, res.json()['code']), (409, 'TOO_EARLY'))

    def test_window_lasts_48_hours_after_the_end(self):
        testing.move_to_past(self.session, hours_ago_end=47)
        self.assertEqual(self.report(self.learner, self.tutor, True).status_code, 204)

    def test_cannot_answer_after_the_window(self):
        testing.move_to_past(self.session, hours_ago_end=49)
        res = self.report(self.learner, self.tutor, True)
        self.assertEqual((res.status_code, res.json()['code']), (409, 'WINDOW_CLOSED'))
        self.assertFalse(AttendanceReport.objects.exists())

    def test_completed_session_can_still_be_answered_inside_the_window(self):
        testing.move_to_past(self.session, hours_ago_end=2)
        self.client.force_authenticate(self.learner)
        self.client.get('/api/sessions/mine/')  # el cierre automático la pasa a realizada
        self.assertEqual(self.reload().status, 'COMPLETED')
        self.assertEqual(self.report(self.tutor, self.learner, False).status_code, 204)

    def test_cannot_answer_for_yourself(self):
        self.started()
        res = self.report(self.learner, self.learner, True)
        self.assertEqual((res.status_code, res.json()['code']), (400, 'INVALID'))

    def test_a_learner_cannot_answer_for_another_learner(self):
        other = testing.account('otro@unal.edu.co', 'Otro Aprendiz')
        post = testing.offer(self.tutor, days=5, capacity=2)
        services.respond(self.learner, post.pk, '', charge=False)
        services.respond(other, post.pk, '', charge=False)
        group = post.sessions.get()
        self.started(group)
        res = self.report(self.learner, other, False, session=group)
        self.assertEqual((res.status_code, res.json()['code']), (400, 'INVALID'))

    def test_outsiders_cannot_answer(self):
        self.started()
        outsider = testing.account('fuera@unal.edu.co', 'Fuera')
        res = self.report(outsider, self.tutor, False)
        self.assertEqual(res.status_code, 403)

    def test_cancelled_session_cannot_be_answered(self):
        services.cancel_session(self.learner, self.session.pk)
        self.started()
        res = self.report(self.learner, self.tutor, True)
        self.assertEqual((res.status_code, res.json()['code']), (409, 'STATE'))

    def test_bad_payload_is_rejected_in_spanish(self):
        self.started()
        self.client.force_authenticate(self.learner)
        url = f'/api/sessions/{self.session.pk}/attendance/'
        self.assertEqual(self.client.post(url, {'attended': True}, format='json').status_code, 400)
        res = self.client.post(url, {'account_id': self.tutor.pk, 'attended': 'sí'}, format='json')
        self.assertEqual((res.status_code, res.json()['code']), (400, 'INVALID'))

    def test_agenda_shows_what_i_answered_and_what_they_said_of_me(self):
        self.started()
        self.report(self.tutor, self.learner, False)
        self.client.force_authenticate(self.learner)
        row = self.client.get('/api/sessions/mine/').json()[0]
        self.assertIs(row['my_attendance'], False)
        self.assertIsNone(row['counterparts'][0]['attended'])  # el aprendiz aún no responde por la tutora
        self.assertTrue(row['attendance_closes_at'])
        self.report(self.learner, self.tutor, True)
        self.client.force_authenticate(self.tutor)
        row = self.client.get('/api/sessions/mine/').json()[0]
        self.assertIs(row['my_attendance'], True)
        self.assertIs(row['counterparts'][0]['attended'], False)


def absent(tutor, learner, days_ago: float):
    """Una tutoría ya pasada en la que la otra parte dijo que `learner` no asistió."""
    session = testing.scheduled_session(tutor, learner, days=1 + days_ago, price=0)
    testing.move_to_past(session, hours_ago_end=24 * days_ago)
    AttendanceReport.objects.create(session=session, reporter=tutor, attendee=learner, attended=False)
    return session


class BlockTests(APITestCase):
    """RF-34: 3 inasistencias en 30 días impiden agendar tutorías nuevas."""

    def setUp(self):
        cache.clear()
        self.tutor = testing.tutor('tutora@unal.edu.co', name='Tutora Uno')
        self.learner = testing.account('aprendiz@unal.edu.co', 'Aprendiz Uno')

    def test_two_absences_do_not_block(self):
        absent(self.tutor, self.learner, 1)
        absent(self.tutor, self.learner, 2)
        attendance.assert_can_schedule(self.learner)
        self.assertIsNone(attendance.standing(self.learner.pk)['blocked_until'])

    def test_third_absence_blocks_until_the_oldest_of_them_is_30_days_old(self):
        for days in (1, 2, 3):
            oldest = absent(self.tutor, self.learner, days)
        info = attendance.standing(self.learner.pk)
        self.assertEqual(info['absences'], 3)
        start = Post.objects.get(pk=oldest.post_id).starts_at
        self.assertEqual(info['blocked_until'], start + timedelta(days=30))
        with self.assertRaises(DomainError) as ctx:
            attendance.assert_can_schedule(self.learner)
        self.assertEqual(ctx.exception.code, 'ABSENCE_BLOCK')
        self.assertIn('Podrás agendar tutorías nuevas desde el', ctx.exception.detail)

    def test_block_ends_by_itself(self):
        for days in (1, 2, 3):
            absent(self.tutor, self.learner, days)
        later = timezone.now() + timedelta(days=28)  # la más antigua (hace 3 días) ya cumplió 30
        self.assertIsNone(attendance.standing(self.learner.pk, now=later)['blocked_until'])

    def test_absences_older_than_30_days_do_not_count(self):
        absent(self.tutor, self.learner, 31)
        absent(self.tutor, self.learner, 2)
        absent(self.tutor, self.learner, 1)
        self.assertEqual(attendance.standing(self.learner.pk)['absences'], 2)
        attendance.assert_can_schedule(self.learner)

    def test_tutor_seen_by_another_learner_is_not_absent(self):
        """Clase grupal: un aprendiz dice que la tutora no vino, otro dice que sí. No cuenta como inasistencia."""
        a, b = testing.account('a@unal.edu.co', 'Ana'), testing.account('b@unal.edu.co', 'Beto')
        post = testing.offer(self.tutor, days=2, capacity=2)
        services.respond(a, post.pk, '', charge=False)
        services.respond(b, post.pk, '', charge=False)
        group = post.sessions.get()
        testing.move_to_past(group, hours_ago_end=3)
        AttendanceReport.objects.create(session=group, reporter=a, attendee=self.tutor, attended=False)
        AttendanceReport.objects.create(session=group, reporter=b, attendee=self.tutor, attended=True)
        self.assertEqual(attendance.standing(self.tutor.pk)['absences'], 0)

    def test_blocked_person_cannot_publish_apply_or_take_a_seat(self):
        for days in (1, 2, 3):
            absent(self.tutor, self.learner, days)
        with self.assertRaises(DomainError) as ctx:
            services.create_post(self.learner, {})
        self.assertEqual(ctx.exception.code, 'ABSENCE_BLOCK')
        other_tutor = testing.tutor('otra@unal.edu.co', name='Otra Tutora')
        offer = testing.offer(other_tutor, days=5)
        self.client.force_authenticate(self.learner)
        res = self.client.post(f'/api/posts/{offer.pk}/responses/', {'message': ''}, format='json')
        self.assertEqual((res.status_code, res.json()['code']), (403, 'ABSENCE_BLOCK'))
        paid = testing.offer(other_tutor, days=6, price=20000)
        self.assertEqual(services.seat_blocker(paid, self.learner).code, 'ABSENCE_BLOCK')

    def test_blocked_tutor_cannot_accept_but_can_decline_a_direct_request(self):
        learner2 = testing.account('l2@unal.edu.co', 'Luisa')
        # La tutora faltó a tres tutorías: los aprendices lo reportaron.
        for days in (1, 2, 3):
            s = testing.scheduled_session(self.tutor, testing.account(f'x{days}@unal.edu.co', f'X{days}'),
                                          days=1 + days, price=0)
            testing.move_to_past(s, hours_ago_end=24 * days)
            learner = s.participants.get(role='LEARNER').account
            AttendanceReport.objects.create(session=s, reporter=learner, attendee=self.tutor, attended=False)
        post = Post.objects.create(author=learner2, target_tutor=self.tutor, type=Post.Type.REQUEST,
                                   subject=self.tutor.tutor_profile.subjects.first(), title='Ayuda',
                                   modality=Post.Modality.VIRTUAL, starts_at=testing.in_days(4),
                                   ends_at=testing.in_days(4) + timedelta(hours=1), price=0)
        with self.assertRaises(DomainError) as ctx:
            services.answer_direct_request(self.tutor, post.pk, True)
        self.assertEqual(ctx.exception.code, 'ABSENCE_BLOCK')
        self.assertIsNone(services.answer_direct_request(self.tutor, post.pk, False))

    def test_blocked_person_keeps_and_can_cancel_what_was_already_scheduled(self):
        upcoming = testing.scheduled_session(self.tutor, self.learner, days=10, price=0)
        for days in (1, 2, 3):
            absent(self.tutor, self.learner, days)
        services.cancel_session(self.learner, upcoming.pk)
        self.assertEqual(TutoringSession.objects.get(pk=upcoming.pk).status, 'CANCELLED')

    def test_my_attendance_endpoint(self):
        for days in (1, 2, 3):
            absent(self.tutor, self.learner, days)
        self.client.force_authenticate(self.learner)
        body = self.client.get('/api/attendance/mine/').json()
        self.assertEqual((body['absences'], body['limit'], body['period_days']), (3, 3, 30))
        self.assertTrue(body['blocked_until'])
        self.client.force_authenticate(self.tutor)
        self.assertIsNone(self.client.get('/api/attendance/mine/').json()['blocked_until'])

    def test_cannot_choose_someone_who_got_blocked_while_waiting(self):
        """Quien se postuló y luego quedó bloqueado no se puede elegir. Al autor no se le cuentan sus inasistencias."""
        author = testing.account('autor@unal.edu.co', 'Autora Dos')
        request = Post.objects.create(author=author, type=Post.Type.REQUEST,
                                      subject=self.tutor.tutor_profile.subjects.first(), title='Ayuda',
                                      modality=Post.Modality.VIRTUAL, starts_at=testing.in_days(4),
                                      ends_at=testing.in_days(4) + timedelta(hours=1), price=0)
        response = services.respond(self.tutor, request.pk, 'Te ayudo con gusto con este tema del parcial.', charge=False)
        for days in (1, 2, 3):  # después de postularse, la tutora falta tres veces
            s = testing.scheduled_session(self.tutor, testing.account(f'y{days}@unal.edu.co', f'Y{days}'),
                                          days=5 + days, price=0)
            testing.move_to_past(s, hours_ago_end=24 * days)
            AttendanceReport.objects.create(session=s, reporter=s.participants.get(role='LEARNER').account,
                                            attendee=self.tutor, attended=False)
        with self.assertRaises(DomainError) as ctx:
            services.accept(author, response.pk)
        self.assertEqual(ctx.exception.code, 'ABSENCE_BLOCK')
        self.assertNotIn('inasistencias', ctx.exception.detail)
        self.assertEqual(Post.objects.get(pk=request.pk).status, Post.Status.OPEN)
        request.price = 20000
        request.save(update_fields=['price'])
        self.assertEqual(services.seat_blocker(request, author, response).code, 'ABSENCE_BLOCK')
