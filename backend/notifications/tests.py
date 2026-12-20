"""Correos de tutorías: cola idempotente, recordatorios, envío con reintentos y cliente de Gmail.

Ninguna prueba toca la red: Gmail y el token de Google se simulan. Los secretos son inventados.
Corre con: python manage.py test notifications
"""
import base64
import email
from datetime import datetime, timedelta, timezone as dt_timezone
from io import StringIO
from unittest import mock

import requests
from django.core.cache import cache
from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework.test import APITestCase

from config import testing
from notifications import gmail, messages, services
from notifications.models import Notification
from tutoring import scheduling, services as tutoring_services
from tutoring.models import Post

K, S = Notification.Kind, Notification.Status
GMAIL = dict(GMAIL_SENDER='tutorias@example.com', GMAIL_CLIENT_ID='cid', GMAIL_CLIENT_SECRET='csecret',
             GMAIL_REFRESH_TOKEN='rtoken', APP_URL='https://app.example')


class FakeSender:
    """Reemplaza a GmailSender: guarda lo enviado o falla como se le indique."""

    def __init__(self, error=None):
        self.sent, self.error = [], error

    def send(self, to, subject, body, *, html_body=None):
        if self.error:
            raise self.error
        self.sent.append((to, subject, body, html_body))
        return f'msg-{len(self.sent)}'


class Base(APITestCase):
    def setUp(self):
        cache.clear()
        self.tutor = testing.tutor('tutor@unal.edu.co', name='Tutora Uno')
        self.learner = testing.account('aprendiz@unal.edu.co', 'Aprendiz Uno')
        self.session = testing.scheduled_session(self.tutor, self.learner, days=3, hour=10)
        self.start = self.session.post.starts_at

    def rows(self, **filters):
        return Notification.objects.filter(session=self.session, **filters)

    def kinds(self, account=None):
        qs = self.rows(recipient=account) if account else self.rows()
        return sorted(qs.values_list('kind', flat=True))


class EnqueueTests(Base):
    def test_scheduling_queues_confirmation_and_both_reminders_for_tutor_and_learner(self):
        want = sorted([K.CONFIRMATION, K.REMINDER_24H, K.REMINDER_1H])
        self.assertEqual(self.kinds(self.tutor), want)
        self.assertEqual(self.kinds(self.learner), want)
        r24 = self.rows(kind=K.REMINDER_24H, recipient=self.learner).get()
        r1 = self.rows(kind=K.REMINDER_1H, recipient=self.learner).get()
        self.assertEqual(r24.send_at, self.start - timedelta(hours=24))
        self.assertEqual(r1.send_at, self.start - timedelta(hours=1))
        self.assertEqual((r24.status, r24.to_email), (S.PENDING, 'aprendiz@unal.edu.co'))

    def test_enqueuing_the_same_thing_again_adds_nothing(self):
        before = Notification.objects.count()
        ids = [p.account_id for p in self.session.participants.all()]
        services.notify_scheduled(self.session.pk, ids)
        services.notify_scheduled(self.session.pk, ids)
        self.assertEqual(Notification.objects.count(), before)

    def test_database_enforces_one_row_per_session_kind_recipient_and_time(self):
        from django.db import IntegrityError, transaction
        row = self.rows(kind=K.CONFIRMATION, recipient=self.learner).get()
        with self.assertRaises(IntegrityError), transaction.atomic():
            Notification.objects.create(session=self.session, kind=row.kind, recipient=self.learner,
                                        to_email=row.to_email, starts_at=row.starts_at, send_at=row.send_at)

    def test_demo_accounts_never_get_emails(self):
        demo = testing.tutor('demo.valeria@unal.edu.co', name='Valeria Demo')
        session = testing.scheduled_session(demo, testing.account('real@unal.edu.co'), days=4)
        got = set(Notification.objects.filter(session=session).values_list('to_email', flat=True))
        self.assertEqual(got, {'real@unal.edu.co'})

    def test_a_reminder_whose_time_already_passed_is_not_queued(self):
        """Agendada con 10 horas de margen: el recordatorio de 24 h ya no tiene sentido."""
        Notification.objects.all().delete()
        accounts = [self.tutor, self.learner]
        services.schedule_reminders(self.session, accounts, now=self.start - timedelta(hours=10))
        self.assertEqual(sorted(set(self.rows().values_list('kind', flat=True))), [K.REMINDER_1H])

    def test_nothing_is_queued_for_a_session_that_already_started(self):
        Notification.objects.all().delete()
        services.schedule_reminders(self.session, [self.learner], now=self.start + timedelta(minutes=1))
        self.assertFalse(Notification.objects.exists())

    def test_cancelling_queues_a_notice_for_everyone(self):
        tutoring_services.cancel_session(self.learner, self.session.pk)
        self.assertEqual(self.rows(kind=K.CANCELLED).count(), 2)
        tutoring_services.cancel_session(self.learner, self.session.pk)  # cancelar de nuevo no repite el aviso
        self.assertEqual(self.rows(kind=K.CANCELLED).count(), 2)

    def test_withdrawing_the_post_notifies_the_participants(self):
        tutoring_services.cancel_post(self.tutor, self.session.post_id)
        self.assertEqual(self.rows(kind=K.CANCELLED).count(), 2)

    def test_leaving_a_group_class_notifies_only_the_one_who_left_and_the_tutor(self):
        post = testing.offer(self.tutor, days=9, capacity=2)
        other = testing.account('otra@unal.edu.co')
        for who in (self.learner, other):
            tutoring_services.respond(who, post.pk, '')
        group = post.sessions.get()
        scheduling.leave_offer(other, post.pk)
        notices = Notification.objects.filter(session=group, kind=K.SEAT_LEFT)
        self.assertEqual(sorted(notices.values_list('recipient__email', flat=True)),
                         ['otra@unal.edu.co', 'tutor@unal.edu.co'])

    def test_joining_a_group_class_confirms_the_newcomer_without_repeating_the_tutor(self):
        post = testing.offer(self.tutor, days=9, capacity=3)
        first, second = testing.account('uno@unal.edu.co'), testing.account('dos@unal.edu.co')
        tutoring_services.respond(first, post.pk, '')
        tutoring_services.respond(second, post.pk, '')
        confirmations = Notification.objects.filter(session__post=post, kind=K.CONFIRMATION)
        self.assertEqual(sorted(confirmations.values_list('recipient__email', flat=True)),
                         ['dos@unal.edu.co', 'tutor@unal.edu.co', 'uno@unal.edu.co'])

    def test_direct_request_acceptance_queues_for_both(self):
        learner = testing.account('directo@unal.edu.co')
        start = testing.in_days(6, 14)
        slot_tutor = testing.tutor('tutor2@unal.edu.co', slots=[(start - timedelta(hours=1), start + timedelta(hours=3))])
        post = tutoring_services.create_direct_request(learner, slot_tutor, {
            'subject': slot_tutor.tutor_profile.subjects.first(), 'title': 'Ayuda con límites', 'description': '',
            'modality': Post.Modality.VIRTUAL, 'place': '', 'price': 0, 'starts_at': start,
            'ends_at': start + timedelta(hours=1)})
        tutoring_services.answer_direct_request(slot_tutor, post.pk, True)
        self.assertEqual(Notification.objects.filter(session__post=post, kind=K.CONFIRMATION).count(), 2)

    def test_accepting_an_application_queues_for_both(self):
        start = testing.in_days(7, 9)
        post = tutoring_services.create_post(self.learner, {
            'type': Post.Type.REQUEST, 'subject': testing.subject(), 'title': 'Necesito ayuda', 'description': '',
            'modality': Post.Modality.VIRTUAL, 'place': '', 'price': 0, 'capacity': 1,
            'starts_at': start, 'ends_at': start + timedelta(hours=1)})
        response = tutoring_services.respond(self.tutor, post.pk, 'Puedo ayudarte con eso, llevo dos años enseñando.')
        tutoring_services.accept(self.learner, response.pk)
        self.assertEqual(Notification.objects.filter(session__post=post, kind=K.CONFIRMATION).count(), 2)


class BackfillTests(Base):
    def test_sessions_scheduled_before_the_queue_existed_get_their_reminders(self):
        Notification.objects.all().delete()
        now = self.start - timedelta(hours=23)
        self.assertEqual(services.backfill_reminders(now), 4)  # 24h y 1h para tutor y aprendiz
        self.assertEqual(services.backfill_reminders(now), 0)  # idempotente
        self.assertFalse(self.rows(kind=K.CONFIRMATION).exists())  # no se confirma lo viejo

    def test_it_does_not_touch_people_who_already_have_rows(self):
        before = Notification.objects.count()
        self.assertEqual(services.backfill_reminders(self.start - timedelta(hours=23)), 0)
        self.assertEqual(Notification.objects.count(), before)

    def test_far_away_sessions_wait_for_their_turn(self):
        Notification.objects.all().delete()
        self.assertEqual(services.backfill_reminders(self.start - timedelta(days=2)), 0)


@override_settings(**GMAIL)
class DeliveryTests(Base):
    def run_at(self, when, sender=None, **kw):
        sender = sender or FakeSender()
        return services.deliver_due(now=when, sender=sender, **kw), sender

    def test_sends_what_is_due_and_marks_it_sent(self):
        report, sender = self.run_at(timezone.now() + timedelta(minutes=1))
        self.assertEqual((report.sent, report.failed), (2, 0))  # las dos confirmaciones
        self.assertEqual({to for to, *_ in sender.sent}, {'tutor@unal.edu.co', 'aprendiz@unal.edu.co'})
        row = self.rows(kind=K.CONFIRMATION, recipient=self.learner).get()
        self.assertEqual((row.status, row.attempts), (S.SENT, 1))
        self.assertTrue(row.provider_message_id.startswith('msg-'))
        self.assertIsNotNone(row.sent_at)

    def test_running_again_never_sends_the_same_email_twice(self):
        when = timezone.now() + timedelta(minutes=1)
        self.run_at(when)
        report, sender = self.run_at(when + timedelta(minutes=5))
        self.assertEqual((report.sent, sender.sent), (0, []))

    def test_reminders_go_out_at_24h_and_1h_and_not_before(self):
        self.run_at(timezone.now() + timedelta(minutes=1))  # confirmaciones
        _, early = self.run_at(self.start - timedelta(hours=25))
        self.assertEqual(early.sent, [])
        _, day = self.run_at(self.start - timedelta(hours=23, minutes=55))
        self.assertEqual(len(day.sent), 2)
        self.assertTrue(all('24 horas' in subject for _, subject, *_ in day.sent))
        _, hour = self.run_at(self.start - timedelta(minutes=55))
        self.assertEqual(len(hour.sent), 2)
        self.assertTrue(all('1 hora' in subject for _, subject, *_ in hour.sent))

    def test_limit_caps_one_run(self):
        report, _ = self.run_at(timezone.now() + timedelta(minutes=1), limit=1)
        self.assertEqual(report.sent, 1)

    def test_cancelled_session_drops_its_pending_reminders_but_sends_the_notice(self):
        tutoring_services.cancel_session(self.tutor, self.session.pk)
        report, sender = self.run_at(self.start - timedelta(hours=23, minutes=55))
        subjects = [s for _, s, *_ in sender.sent]
        self.assertTrue(all(s.startswith('Tutoría cancelada') for s in subjects), subjects)
        self.assertEqual(len(subjects), 2)
        self.assertEqual(self.rows(kind=K.REMINDER_24H, status=S.SKIPPED).count(), 2)
        self.assertEqual(self.rows(kind=K.CONFIRMATION, status=S.SKIPPED).count(), 2)

    def test_a_reminder_that_arrives_too_late_is_dropped(self):
        report, sender = self.run_at(self.start - timedelta(minutes=10))  # el 1 h llega 50 min tarde
        reminders = self.rows(kind=K.REMINDER_1H)
        self.assertTrue(all(r.status == S.SKIPPED for r in reminders))
        self.assertFalse([s for _, s, *_ in sender.sent if '1 hora' in s])

    def test_a_person_who_left_does_not_get_reminders(self):
        post = testing.offer(self.tutor, days=9, capacity=2)
        other = testing.account('otra@unal.edu.co')
        for who in (self.learner, other):
            tutoring_services.respond(who, post.pk, '')
        scheduling.leave_offer(other, post.pk)
        _, sender = self.run_at(post.starts_at - timedelta(hours=23, minutes=55))
        reminders_to_other = [1 for to, s, *_ in sender.sent if to == 'otra@unal.edu.co' and 'horas' in s]
        self.assertEqual(reminders_to_other, [])

    def test_demo_rows_are_skipped_even_if_they_exist(self):
        row = self.rows(kind=K.CONFIRMATION, recipient=self.learner).get()
        Notification.objects.filter(pk=row.pk).update(to_email='demo.alguien@unal.edu.co')
        _, sender = self.run_at(timezone.now() + timedelta(minutes=1))
        self.assertNotIn('demo.alguien@unal.edu.co', [to for to, *_ in sender.sent])
        self.assertEqual(Notification.objects.get(pk=row.pk).status, S.SKIPPED)

    def test_temporary_failure_is_retried_later_with_backoff(self):
        now = timezone.now() + timedelta(minutes=1)
        report, _ = self.run_at(now, FakeSender(gmail.GmailError('503', retryable=True)))
        self.assertEqual((report.sent, report.retry), (0, 2))
        row = self.rows(kind=K.CONFIRMATION, recipient=self.learner).get()
        self.assertEqual((row.status, row.attempts, row.last_error), (S.PENDING, 1, '503'))
        self.assertEqual(row.next_attempt_at, now + services.RETRY_DELAYS[0])
        _, sender = self.run_at(now + timedelta(minutes=1))  # todavía no toca
        self.assertEqual(sender.sent, [])
        report, sender = self.run_at(now + services.RETRY_DELAYS[0] + timedelta(seconds=1))
        self.assertEqual(report.sent, 2)
        self.assertEqual(self.rows(kind=K.CONFIRMATION, recipient=self.learner).get().attempts, 2)

    def test_gives_up_after_the_maximum_attempts(self):
        now = timezone.now() + timedelta(minutes=1)
        failing = FakeSender(gmail.GmailError('500', retryable=True))
        for _ in range(services.MAX_ATTEMPTS):
            report, _ = self.run_at(now, failing)
            now += timedelta(hours=7)  # más que el mayor retraso, y antes de que empiece la tutoría
        row = self.rows(kind=K.CONFIRMATION, recipient=self.learner).get()
        self.assertEqual((row.status, row.attempts), (S.FAILED, services.MAX_ATTEMPTS))
        self.assertEqual(report.failed, 2)
        _, sender = self.run_at(now)
        # Los recordatorios de 24 h pueden vencer en este salto; la confirmación fallida no se reintenta.
        self.assertEqual([s for _, s, *_ in sender.sent if s.startswith('Tutoría agendada')], [])

    def test_permanent_failure_is_not_retried(self):
        report, _ = self.run_at(timezone.now() + timedelta(minutes=1), FakeSender(gmail.GmailError('400', retryable=False)))
        self.assertEqual((report.failed, report.retry), (2, 0))
        self.assertEqual(self.rows(kind=K.CONFIRMATION, status=S.FAILED).count(), 2)

    def test_rejected_credentials_stop_the_run_and_keep_everything_queued(self):
        report, _ = self.run_at(timezone.now() + timedelta(minutes=1), FakeSender(gmail.GmailAuthError('invalid_grant')))
        self.assertIn('invalid_grant', report.auth_error)
        row = self.rows(kind=K.CONFIRMATION, recipient=self.learner).get()
        self.assertEqual((row.status, row.attempts), (S.PENDING, 0))  # la configuración no gasta intentos

    def test_an_email_being_sent_by_another_process_is_not_sent_again(self):
        now = timezone.now() + timedelta(minutes=1)
        self.rows(kind=K.CONFIRMATION).update(status=S.SENDING, claimed_at=now - timedelta(minutes=1), attempts=1)
        _, sender = self.run_at(now)
        self.assertEqual(sender.sent, [])

    def test_an_abandoned_claim_is_picked_up_again(self):
        now = timezone.now() + timedelta(minutes=1)
        self.rows(kind=K.CONFIRMATION).update(status=S.SENDING, attempts=1,
                                              claimed_at=now - services.CLAIM_TIMEOUT - timedelta(minutes=1))
        report, _ = self.run_at(now)
        self.assertEqual(report.sent, 2)

    def test_a_broken_email_does_not_stop_the_others(self):
        sender = FakeSender()
        with mock.patch('notifications.messages.render', side_effect=[KeyError('x'), ('Asunto', 'Cuerpo', '<p></p>')]), \
                self.assertLogs('notifications.services', 'ERROR'):
            report, _ = self.run_at(timezone.now() + timedelta(minutes=1), sender)
        self.assertEqual((report.failed, report.sent), (1, 1))


class WithoutCredentialsTests(Base):
    def test_everything_stays_queued_and_nothing_fails(self):
        report = services.deliver_due(now=timezone.now() + timedelta(minutes=1), sender=FakeSender())
        self.assertFalse(report.configured)
        self.assertEqual((report.sent, report.waiting), (0, 2))
        self.assertEqual(self.rows(status=S.PENDING).count(), 6)

    def test_command_exits_cleanly_and_says_what_is_missing(self):
        out = StringIO()
        with override_settings(GMAIL_SENDER='', GMAIL_CLIENT_ID='', GMAIL_CLIENT_SECRET='', GMAIL_REFRESH_TOKEN=''):
            call_command('send_due_notifications', stdout=out)
        text = out.getvalue()
        self.assertIn('Gmail sin configurar', text)
        for name in ('GMAIL_SENDER', 'GMAIL_CLIENT_ID', 'GMAIL_CLIENT_SECRET', 'GMAIL_REFRESH_TOKEN'):
            self.assertIn(name, text)
        self.assertEqual(self.rows(status=S.PENDING).count(), 6)

    def test_a_single_missing_setting_is_enough_to_stay_off(self):
        with override_settings(**{**GMAIL, 'GMAIL_REFRESH_TOKEN': ''}):
            self.assertFalse(gmail.is_configured())
            self.assertEqual(gmail.missing_settings(), ['GMAIL_REFRESH_TOKEN'])


@override_settings(**GMAIL)
class CommandTests(Base):
    def google(self, send_status=200):
        def post(url, **kw):
            if url == gmail.TOKEN_URL:
                return mock.Mock(status_code=200, json=lambda: {'access_token': 'at', 'expires_in': 3600})
            return mock.Mock(status_code=send_status, json=lambda: {'id': 'gm-1'})
        return mock.patch('notifications.gmail.requests.post', side_effect=post)

    def run_command(self):
        out = StringIO()
        call_command('send_due_notifications', stdout=out, stderr=StringIO())
        return out.getvalue()

    def test_command_sends_due_mail_once(self):
        with self.google() as post:
            self.assertIn('Enviados: 2', self.run_command())
            self.assertIn('Enviados: 0', self.run_command())
        sends = [c for c in post.call_args_list if c.args[0] == gmail.SEND_URL]
        self.assertEqual(len(sends), 2)

    def test_command_reports_rejected_credentials_as_an_error(self):
        rejected = mock.Mock(status_code=400, json=lambda: {'error': 'invalid_grant'})
        with mock.patch('notifications.gmail.requests.post', return_value=rejected), self.assertRaises(CommandError):
            call_command('send_due_notifications', stdout=StringIO(), stderr=StringIO())
        self.assertEqual(self.rows(kind=K.CONFIRMATION, status=S.PENDING).count(), 2)

    def test_command_backfills_reminders_for_old_sessions(self):
        Notification.objects.all().delete()
        Post.objects.filter(pk=self.session.post_id).update(starts_at=timezone.now() + timedelta(hours=20),
                                                            ends_at=timezone.now() + timedelta(hours=21))
        with self.google():
            self.run_command()
        kinds = set(self.rows().values_list('kind', flat=True))
        self.assertEqual(kinds, {K.REMINDER_1H})  # el de 24 h ya pasó y no se manda con retraso de 4 horas


@override_settings(**GMAIL)
class ContentTests(Base):
    def render(self, kind, account=None, **extra):
        row = self.rows(kind=kind, recipient=account or self.learner).get()
        for k, v in extra.items():
            setattr(row, k, v)
        return messages.render(Notification.objects.select_related('session__post__subject', 'recipient').get(pk=row.pk)
                               if not extra else row)

    def test_confirmation_has_title_colombian_time_role_and_link(self):
        subject, body, html = self.render(K.CONFIRMATION)
        self.assertEqual(subject, 'Tutoría agendada: Clase de prueba')
        local = timezone.localtime(self.start)
        self.assertIn(f'{local.day} de ', body)
        self.assertIn('10:00 a. m. a 11:00 a. m.', body)
        self.assertIn('Hola Aprendiz,', body)
        self.assertIn('Tu rol: aprendiz', body)
        self.assertIn('Con: Tutora Uno', body)
        self.assertIn('https://app.example/mis-tutorias', body)
        self.assertIn('https://app.example/mis-tutorias', html)
        self.assertIn('Tutoría agendada', html)
        self.assertIn('Clase de prueba', html)
        self.assertIn('Tu rol', html)
        self.assertIn('Aprendiz', html)

    def test_scheduled_kinds_include_plain_and_html(self):
        for kind in (K.CONFIRMATION, K.REMINDER_24H, K.REMINDER_1H):
            subject, text, html = self.render(kind)
            self.assertTrue(subject)
            self.assertIn('Hola Aprendiz', text)
            self.assertIn('Inteligencia Humana', text)
            self.assertIn('<html', html.lower())
            self.assertIn('mis-tutorias', html)
            self.assertNotIn('<script', html.lower())

    def test_time_is_shown_in_bogota_whatever_the_server_zone(self):
        utc = datetime(2026, 12, 14, 20, 0, tzinfo=dt_timezone.utc)  # 3:00 p. m. en Bogotá
        self.assertEqual(messages.when(utc, utc + timedelta(hours=1)),
                         'lunes 14 de diciembre de 2026, 3:00 p. m. a 4:00 p. m.')

    def test_a_learner_never_sees_other_learners_and_nobody_sees_contact_data(self):
        post = testing.offer(self.tutor, days=9, capacity=3)
        a, b = testing.account('ana@unal.edu.co', 'Ana Gómez'), testing.account('beto@unal.edu.co', 'Beto Ruiz')
        a.phone = '3001234567'
        a.save()
        for who in (a, b):
            tutoring_services.respond(who, post.pk, '')
        group = post.sessions.get()
        for who in (a, b, self.tutor):
            n = Notification.objects.select_related('session__post__subject', 'recipient').get(
                session=group, kind=K.CONFIRMATION, recipient=who)
            _, body, _html = messages.render(n)
            self.assertNotIn('3001234567', body)
            self.assertNotIn('@unal.edu.co', body.replace(who.email, ''))
            if who is a:
                self.assertNotIn('Beto', body)
                self.assertIn('Con: Tutora Uno', body)
            if who is self.tutor:
                self.assertIn('Con: Ana Gómez, Beto Ruiz', body)

    def test_in_person_shows_the_place(self):
        post = testing.offer(self.tutor, days=8, modality=Post.Modality.IN_PERSON, place='Biblioteca Central, sala 2')
        tutoring_services.respond(self.learner, post.pk, '')
        n = Notification.objects.select_related('session__post__subject', 'recipient').get(
            session__post=post, kind=K.CONFIRMATION, recipient=self.learner)
        _subject, body, html = messages.render(n)
        self.assertIn('Lugar: Biblioteca Central, sala 2', body)
        self.assertIn('Biblioteca Central', html)


def google_post(token=None, send=None):
    """Simula las dos llamadas a Google: el token y el envío."""
    token = token or mock.Mock(status_code=200, json=lambda: {'access_token': 'at-1', 'expires_in': 3600})
    send = send or mock.Mock(status_code=200, json=lambda: {'id': 'gm-123'})

    def post(url, **kw):
        return token if url == gmail.TOKEN_URL else send
    return mock.patch('notifications.gmail.requests.post', side_effect=post)


@override_settings(**GMAIL)
class SeatLeftTests(Base):
    """Entregar un cupo (learner_left): aviso a quien entregó y al tutor, con textos distintos (Issue: calendario)."""

    def setUp(self):
        super().setUp()
        self.post = testing.offer(self.tutor, days=9, capacity=3)
        self.other = testing.account('otra@unal.edu.co', 'Otra Persona')
        for who in (self.learner, self.other):
            tutoring_services.respond(who, self.post.pk, '')
        self.group = self.post.sessions.get()

    def group_rows(self, **filters):
        return Notification.objects.filter(session=self.group, **filters)

    def test_leaving_queues_one_notice_for_the_one_who_left_and_one_for_the_tutor(self):
        scheduling.leave_offer(self.other, self.post.pk)
        seat_left = self.group_rows(kind=K.SEAT_LEFT)
        self.assertEqual(sorted(seat_left.values_list('recipient__email', flat=True)),
                         ['otra@unal.edu.co', 'tutor@unal.edu.co'])
        self.assertEqual(self.group_rows(kind=K.CANCELLED).count(), 0, 'la tutoría sigue: no es una cancelación')
        self.assertFalse(self.group_rows(recipient=self.learner, kind=K.SEAT_LEFT).exists(),
                         'quien sigue en la tutoría no recibe el aviso')

    def test_the_same_notice_queued_again_adds_nothing(self):
        scheduling.leave_offer(self.other, self.post.pk)
        services.notify_seat_left(self.group.pk, self.other.pk)
        services.notify_seat_left(self.group.pk, self.other.pk)
        self.assertEqual(self.group_rows(kind=K.SEAT_LEFT).count(), 2)

    def test_both_notices_go_out_and_a_later_cancellation_is_still_sent_to_the_tutor(self):
        scheduling.leave_offer(self.other, self.post.pk)
        sender = FakeSender()
        services.deliver_due(now=timezone.now() + timedelta(minutes=1), sender=sender)
        left = sorted(to for to, subj, *_ in sender.sent if subj.startswith(('Entregaste tu cupo', 'Un aprendiz entregó')))
        self.assertEqual(left, ['otra@unal.edu.co', 'tutor@unal.edu.co'])
        # La clave de idempotencia es por tipo: el aviso de cupo no bloquea la cancelación real que venga después.
        tutoring_services.cancel_session(self.tutor, self.group.pk)
        self.assertEqual(sorted(self.group_rows(kind=K.CANCELLED).values_list('recipient__email', flat=True)),
                         ['aprendiz@unal.edu.co', 'tutor@unal.edu.co'])

    def test_the_learner_and_the_tutor_read_different_texts(self):
        scheduling.leave_offer(self.other, self.post.pk)
        to_learner = messages.render(self.group_rows(kind=K.SEAT_LEFT, recipient=self.other)
                                     .select_related('session__post__subject', 'recipient').get())
        to_tutor = messages.render(self.group_rows(kind=K.SEAT_LEFT, recipient=self.tutor)
                                   .select_related('session__post__subject', 'recipient').get())
        (l_subject, l_text, l_html), (t_subject, t_text, t_html) = to_learner, to_tutor
        self.assertEqual(l_subject, 'Entregaste tu cupo: Clase de prueba')
        self.assertEqual(t_subject, 'Un aprendiz entregó su cupo: Clase de prueba')
        self.assertIn('Tu cupo quedó entregado. Ya no estás en esta tutoría.', l_text)
        self.assertIn('La tutoría sigue para los demás aprendices.', t_text)
        self.assertNotIn('Tu cupo quedó entregado', t_text)
        self.assertNotIn('Ya no estás en esta tutoría', t_text)
        self.assertNotIn('Tutoría cancelada', l_text + t_text)
        self.assertIn('Tu cupo quedó entregado', l_html)
        self.assertIn('La tutoría sigue', t_html)
        self.assertIn('Tu rol: tutor', t_text)
        self.assertNotIn('Otra Persona', t_text, 'el tutor no ve el nombre de quien entregó')
        self.assertNotIn('Otra Persona', l_text, 'quien entregó no ve el nombre de quien entregó')

    def test_a_paid_class_tells_the_learner_the_refund_is_reviewed_not_automatic(self):
        scheduling.leave_offer(self.other, self.post.pk)
        row = self.group_rows(kind=K.SEAT_LEFT, recipient=self.other).select_related('session__post__subject', 'recipient').get()
        row.session.post.price = 20000
        _, text, html = messages.render(row)
        self.assertIn('la administración revisará la devolución; no es automática.', text)
        self.assertIn('la administración revisará la devolución; no es automática.', html)
        row.session.post.price = 0
        _, free_text, _ = messages.render(row)
        self.assertNotIn('devolución', free_text)

    def test_cancelling_the_whole_session_notifies_the_canceller_and_the_tutor(self):
        tutoring_services.cancel_session(self.tutor, self.group.pk)
        self.assertEqual(sorted(self.group_rows(kind=K.CANCELLED).values_list('recipient__email', flat=True)),
                         ['aprendiz@unal.edu.co', 'otra@unal.edu.co', 'tutor@unal.edu.co'])


@override_settings(**GMAIL)
class GmailClientTests(TestCase):
    def sent_message(self, post):
        call = [c for c in post.call_args_list if c.args[0] == gmail.SEND_URL][-1]
        return email.message_from_bytes(base64.urlsafe_b64decode(call.kwargs['json']['raw']))

    def test_refreshes_the_token_then_sends_a_utf8_message(self):
        with google_post() as post:
            message_id = gmail.GmailSender().send('a@unal.edu.co', 'Tutoría agendada: Cálculo', 'Hola, ñandú')
        self.assertEqual(message_id, 'gm-123')
        token_call = post.call_args_list[0]
        self.assertEqual(token_call.kwargs['data'], {'client_id': 'cid', 'client_secret': 'csecret',
                                                     'refresh_token': 'rtoken', 'grant_type': 'refresh_token'})
        send_call = post.call_args_list[1]
        self.assertEqual(send_call.kwargs['headers'], {'Authorization': 'Bearer at-1'})
        msg = self.sent_message(post)
        self.assertEqual(msg['To'], 'a@unal.edu.co')
        self.assertIn('tutorias@example.com', msg['From'])
        self.assertEqual(email.header.decode_header(msg['Subject'])[0][0].decode(), 'Tutoría agendada: Cálculo')
        payloads = msg.get_payload() if msg.is_multipart() else [msg]
        plain = next(p for p in payloads if p.get_content_type() == 'text/plain')
        self.assertIn('ñandú', plain.get_payload(decode=True).decode())

    def test_html_alternative_is_included_when_provided(self):
        with google_post() as post:
            gmail.GmailSender().send('a@unal.edu.co', 'Asunto', 'Texto', html_body='<p>Hola <b>mundo</b></p>')
        msg = self.sent_message(post)
        self.assertTrue(msg.is_multipart())
        types = {p.get_content_type() for p in msg.get_payload()}
        self.assertEqual(types, {'text/plain', 'text/html'})
        html = next(p for p in msg.get_payload() if p.get_content_type() == 'text/html')
        self.assertIn(b'mundo', html.get_payload(decode=True))

    def test_the_access_token_is_reused_between_emails(self):
        sender = gmail.GmailSender()
        with google_post() as post:
            sender.send('a@unal.edu.co', 'Uno', 'x')
            sender.send('b@unal.edu.co', 'Dos', 'x')
        self.assertEqual([c.args[0] for c in post.call_args_list].count(gmail.TOKEN_URL), 1)

    def test_an_expired_token_is_renewed_once_and_the_send_repeated(self):
        sends = iter([mock.Mock(status_code=401, json=lambda: {}), mock.Mock(status_code=200, json=lambda: {'id': 'ok'})])

        def post(url, **kw):
            return mock.Mock(status_code=200, json=lambda: {'access_token': 'at', 'expires_in': 3600}) if url == gmail.TOKEN_URL else next(sends)
        with mock.patch('notifications.gmail.requests.post', side_effect=post) as p:
            self.assertEqual(gmail.GmailSender().send('a@unal.edu.co', 'S', 'x'), 'ok')
        self.assertEqual([c.args[0] for c in p.call_args_list].count(gmail.TOKEN_URL), 2)

    def test_revoked_refresh_token_is_an_auth_error(self):
        rejected = mock.Mock(status_code=400, json=lambda: {'error': 'invalid_grant'})
        with google_post(token=rejected), self.assertRaises(gmail.GmailAuthError) as ctx:
            gmail.GmailSender().send('a@unal.edu.co', 'S', 'x')
        self.assertIn('invalid_grant', str(ctx.exception))
        self.assertNotIn('rtoken', str(ctx.exception))
        self.assertNotIn('csecret', str(ctx.exception))

    def test_server_errors_and_rate_limits_are_retryable(self):
        for status, body in ((500, {}), (503, {}), (429, {}), (403, {'error': {'errors': [{'reason': 'rateLimitExceeded'}]}})):
            with google_post(send=mock.Mock(status_code=status, json=lambda body=body: body)), \
                    self.assertRaises(gmail.GmailError) as ctx:
                gmail.GmailSender().send('a@unal.edu.co', 'S', 'x')
            self.assertTrue(ctx.exception.retryable, status)
            self.assertNotIsInstance(ctx.exception, gmail.GmailAuthError)

    def test_a_bad_recipient_is_permanent(self):
        with google_post(send=mock.Mock(status_code=400, json=lambda: {'error': {'errors': [{'reason': 'invalidArgument'}]}})), \
                self.assertRaises(gmail.GmailError) as ctx:
            gmail.GmailSender().send('a@unal.edu.co', 'S', 'x')
        self.assertFalse(ctx.exception.retryable)

    def test_missing_gmail_send_permission_is_an_auth_error(self):
        denied = mock.Mock(status_code=403, json=lambda: {'error': {'errors': [{'reason': 'insufficientPermissions'}]}})
        with google_post(send=denied), self.assertRaises(gmail.GmailAuthError):
            gmail.GmailSender().send('a@unal.edu.co', 'S', 'x')

    def test_network_errors_are_retryable(self):
        with mock.patch('notifications.gmail.requests.post', side_effect=requests.ConnectionError()), \
                self.assertRaises(gmail.GmailError) as ctx:
            gmail.GmailSender().send('a@unal.edu.co', 'S', 'x')
        self.assertTrue(ctx.exception.retryable)

    def test_a_subject_cannot_inject_headers(self):
        with google_post() as post:
            gmail.GmailSender().send('a@unal.edu.co', 'Hola\r\nBcc: robo@example.com', 'x')
        msg = self.sent_message(post)
        self.assertIsNone(msg['Bcc'])

    def test_an_address_with_a_line_break_is_refused_without_calling_google(self):
        with google_post() as post, self.assertRaises(gmail.GmailError) as ctx:
            gmail.GmailSender().send('a@unal.edu.co\r\nBcc: x@y.z', 'S', 'x')
        self.assertFalse(ctx.exception.retryable)
        self.assertEqual(post.call_count, 0)
