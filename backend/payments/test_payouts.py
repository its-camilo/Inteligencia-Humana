"""Distribución manual de pagos a tutores: evidencias, opiniones, revisión, envío, correos y admin.

Corre con: DB_ENGINE=sqlite python manage.py test payments.test_payouts
Ningún caso toca la red: Gmail se simula con un remitente falso y las evidencias van a un directorio temporal.
"""
import json
import shutil
import tempfile
from datetime import timedelta
from io import StringIO
from pathlib import Path

from django.conf import settings
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from accounts.models import AdminAuditLog
from config import testing
from config.errors import DomainError
from notifications import gmail
from notifications.models import InAppNotification
from reviews.models import Review
from tutoring import lifecycle, services as tutoring_services

from . import evidence, payout_outbox, payouts
from .models import TUTOR_SHARE_PERCENT, Payment, PayoutEmail, PayoutEvidence, PayoutRequest

JPEG = b'\xff\xd8\xff\xe0' + b'0' * 200
PNG = b'\x89PNG\r\n\x1a\n' + b'0' * 200
WEBP = b'RIFF\x00\x00\x00\x00WEBPVP8 ' + b'0' * 200
PDF = b'%PDF-1.4\n' + b'0' * 200
SUMMARY = 'Repasamos derivadas con ejercicios de parciales anteriores.'
GMAIL = dict(GMAIL_SENDER='tutorias.ih@example.com', GMAIL_CLIENT_ID='id-falso', GMAIL_CLIENT_SECRET='secreto-falso',
             GMAIL_REFRESH_TOKEN='token-falso')


def photo(name='practica.jpg', content=JPEG):
    return SimpleUploadedFile(name, content, content_type='image/jpeg')


class FakeSender:
    """Remitente de Gmail simulado: guarda lo que enviaría y puede fallar a propósito."""

    def __init__(self, errors=()):
        self.sent, self._errors = [], list(errors)

    def send(self, to, subject, body, *, html_body=None):
        if self._errors:
            raise self._errors.pop(0)
        self.sent.append((to, subject, body, html_body))
        return f'msg-{len(self.sent)}'


class PayoutBase(APITestCase):
    def setUp(self):
        cache.clear()
        self.evidence_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.evidence_dir, ignore_errors=True)
        override = override_settings(PAYOUT_EVIDENCE_ROOT=self.evidence_dir)
        override.enable()
        self.addCleanup(override.disable)
        self.tutor = testing.tutor('tutora@unal.edu.co', name='Tutora Uno')
        self.l1 = testing.account('aprendiz1@unal.edu.co', 'Laura Gómez')
        self.l2 = testing.account('aprendiz2@unal.edu.co', 'Carlos Ruiz')
        self.free_rider = testing.account('colado@unal.edu.co', 'Sin Pagar')
        self.admin = testing.account('admin@unal.edu.co', 'Admin Plataforma', is_admin=True, is_local_admin=True)
        post = testing.offer(self.tutor, days=3, hour=10, capacity=2, price=25000)
        tutoring_services.respond(self.l1, post.pk, '', charge=False)
        tutoring_services.respond(self.l2, post.pk, '', charge=False)
        self.session = post.sessions.get()
        testing.move_to_past(self.session)
        lifecycle.complete_due_sessions()
        self.session.refresh_from_db()
        self.pay(self.l1)
        self.pay(self.l2)

    def pay(self, learner, cents=2500000):
        return Payment.objects.create(session=self.session, payer=learner, reference=f'REF-{learner.pk}-{Payment.objects.count()}',
                                      amount_in_cents=cents, status=Payment.Status.APPROVED, paid_at=timezone.now())

    def request_payout(self, user=None, summary=SUMMARY, files=None, session=None):
        self.client.force_authenticate(user or self.tutor)
        return self.client.post(f'/api/payments/payouts/sessions/{(session or self.session).pk}/request/',
                                {'summary': summary, 'files': files if files is not None else [photo()]},
                                format='multipart')

    def opinion(self, user, rating=5, comment='Muy clara', session=None):
        self.client.force_authenticate(user)
        return self.client.post(f'/api/payments/payouts/sessions/{(session or self.session).pk}/opinion/',
                                {'rating': rating, 'comment': comment}, format='json')

    def payout(self):
        return PayoutRequest.objects.get(session=self.session)


class EvidenceValidationTests(PayoutBase):
    def test_accepts_the_allowed_types_by_their_signature(self):
        self.assertEqual(evidence.validate_upload(photo('a.jpg', JPEG)), (PayoutEvidence.Kind.PHOTO, 'image/jpeg'))
        self.assertEqual(evidence.validate_upload(photo('a.png', PNG)), (PayoutEvidence.Kind.PHOTO, 'image/png'))
        self.assertEqual(evidence.validate_upload(photo('a.webp', WEBP)), (PayoutEvidence.Kind.PHOTO, 'image/webp'))
        self.assertEqual(evidence.validate_upload(photo('a.pdf', PDF)), (PayoutEvidence.Kind.DOCUMENT, 'application/pdf'))

    def test_rejects_an_executable_renamed_to_an_image(self):
        with self.assertRaises(DomainError) as ctx:
            evidence.validate_upload(photo('virus.jpg', b'MZ\x90\x00' + b'0' * 100))
        self.assertEqual(ctx.exception.code, 'FILE_TYPE')

    def test_extension_must_match_the_real_type(self):
        with self.assertRaises(DomainError) as ctx:
            evidence.validate_upload(photo('foto.png', JPEG))  # JPEG con extensión PNG
        self.assertEqual(ctx.exception.code, 'FILE_TYPE')

    def test_rejects_empty_and_oversized_files(self):
        with self.assertRaises(DomainError) as empty:
            evidence.validate_upload(photo('vacia.jpg', b''))
        self.assertEqual(empty.exception.code, 'FILE_EMPTY')
        big = JPEG + b'0' * (evidence.MAX_PHOTO_BYTES - len(JPEG) + 1)
        with self.assertRaises(DomainError) as too_big:
            evidence.validate_upload(photo('grande.jpg', big))
        self.assertEqual(too_big.exception.code, 'FILE_TOO_LARGE')
        pdf_big = PDF + b'0' * (evidence.MAX_DOCUMENT_BYTES - len(PDF) + 1)
        with self.assertRaises(DomainError) as pdf:
            evidence.validate_upload(photo('grande.pdf', pdf_big))
        self.assertEqual(pdf.exception.code, 'FILE_TOO_LARGE')

    def test_list_needs_a_photo_and_a_sane_count(self):
        with self.assertRaises(DomainError) as none:
            evidence.validate_files([])
        self.assertEqual(none.exception.code, 'EVIDENCE_REQUIRED')
        with self.assertRaises(DomainError) as only_pdf:
            evidence.validate_files([photo('a.pdf', PDF)])
        self.assertEqual(only_pdf.exception.code, 'PHOTO_REQUIRED')
        with self.assertRaises(DomainError) as many:
            evidence.validate_files([photo(f'{i}.jpg') for i in range(evidence.MAX_FILES + 1)])
        self.assertEqual(many.exception.code, 'TOO_MANY_FILES')

    def test_summary_length(self):
        self.assertEqual(evidence.validate_summary(f'  {SUMMARY}  '), SUMMARY)
        with self.assertRaises(DomainError) as short:
            evidence.validate_summary('corto')
        self.assertEqual(short.exception.code, 'SUMMARY_TOO_SHORT')
        with self.assertRaises(DomainError) as long:
            evidence.validate_summary('x' * (evidence.SUMMARY_MAX + 1))
        self.assertEqual(long.exception.code, 'SUMMARY_TOO_LONG')

    def test_original_name_never_reaches_the_storage_path(self):
        self.assertEqual(evidence.safe_name('../../etc/passwd.jpg'), 'passwd.jpg')
        self.assertNotIn('/', evidence.safe_name('a/b\\c.png'))


class SubmitRequestTests(PayoutBase):
    def test_tutor_submits_with_photo_and_learners_become_the_expected_reviewers(self):
        r = self.request_payout(files=[photo('practica.jpg'), photo('pizarra.png', PNG), photo('notas.pdf', PDF)])
        self.assertEqual(r.status_code, 201, r.data)
        payout = self.payout()
        self.assertEqual(payout.status, PayoutRequest.Status.PENDING_OPINIONS)
        self.assertEqual((payout.amount, payout.tutor_amount), (50000, 35000))  # cobrado; el tutor recibe el 70 %
        self.assertEqual(set(payout.expected_reviewers.values_list('pk', flat=True)), {self.l1.pk, self.l2.pk})
        self.assertEqual(r.data['payout']['expected_count'], 2)
        self.assertEqual(r.data['payout']['received_count'], 0)
        kinds = sorted(PayoutEvidence.objects.filter(payout=payout).values_list('kind', flat=True))
        self.assertEqual(kinds, ['DOCUMENT', 'PHOTO', 'PHOTO'])

    def test_files_are_stored_privately_under_a_random_name(self):
        self.request_payout(files=[photo('../../mi foto privada.jpg')])
        ev = PayoutEvidence.objects.get()
        self.assertTrue(ev.file.path.startswith(self.evidence_dir))
        self.assertNotIn('privada', ev.file.name)
        self.assertEqual(ev.original_name, 'mi foto privada.jpg')
        self.assertTrue(Path(ev.file.path).exists())
        self.assertIsNone(ev.file.storage.base_url)

    def test_only_the_tutor_of_the_session_can_request(self):
        self.assertEqual(self.request_payout(self.l1).status_code, 403)
        self.assertEqual(self.request_payout(self.free_rider).status_code, 403)

    def test_session_must_be_completed(self):
        upcoming = testing.scheduled_session(self.tutor, self.free_rider, days=6, hour=9)
        self.assertEqual(self.request_payout(session=upcoming).data['code'], 'NOT_COMPLETED')

    def test_free_session_has_nothing_to_request(self):
        post = testing.offer(self.tutor, days=8, hour=9, price=0)
        tutoring_services.respond(self.l1, post.pk, '', charge=False)
        session = post.sessions.get()
        testing.move_to_past(session)
        lifecycle.complete_due_sessions()
        self.assertEqual(self.request_payout(session=session).data['code'], 'FREE')

    def test_nobody_paid_means_nothing_to_request(self):
        Payment.objects.all().delete()
        self.assertEqual(self.request_payout().data['code'], 'NO_PAYMENTS')

    def test_only_one_request_per_session(self):
        self.request_payout()
        self.assertEqual(self.request_payout().data['code'], 'ALREADY_REQUESTED')
        self.assertEqual(PayoutRequest.objects.count(), 1)

    def test_invalid_files_create_nothing(self):
        r = self.request_payout(files=[photo('virus.jpg', b'MZ' + b'0' * 50)])
        self.assertEqual(r.data['code'], 'FILE_TYPE')
        self.assertFalse(PayoutRequest.objects.exists())
        self.assertFalse(PayoutEvidence.objects.exists())

    def test_learner_status_says_whether_an_opinion_is_needed(self):
        self.client.force_authenticate(self.l1)
        data = self.client.get(f'/api/payments/payouts/sessions/{self.session.pk}/').data
        self.assertEqual(data['role'], 'LEARNER')
        self.assertEqual(data['opinion'], {'required': True, 'done': False, 'review_id': None, 'rating': None})
        self.client.force_authenticate(self.free_rider)
        self.assertEqual(self.client.get(f'/api/payments/payouts/sessions/{self.session.pk}/').status_code, 403)

    def test_tutor_status_shows_can_request_before_and_the_payout_after(self):
        self.client.force_authenticate(self.tutor)
        before = self.client.get(f'/api/payments/payouts/sessions/{self.session.pk}/').data
        self.assertTrue(before['can_request'])
        self.assertIsNone(before['payout'])
        self.request_payout()
        after = self.client.get(f'/api/payments/payouts/sessions/{self.session.pk}/').data
        self.assertFalse(after['can_request'])
        self.assertEqual(after['payout']['status'], 'PENDING_OPINIONS')
        self.assertEqual(after['payout']['status_label'], 'Esperando opiniones de los estudiantes')
        self.assertEqual(len(after['payout']['evidences']), 1)


class OpinionFlowTests(PayoutBase):
    def test_opinions_move_the_request_to_review_only_when_all_payers_gave_one(self):
        self.request_payout()
        r = self.opinion(self.l1, 4, 'Explica bien')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(self.payout().status, PayoutRequest.Status.PENDING_OPINIONS)
        self.assertEqual(self.opinion(self.l2, 5).status_code, 201)
        self.assertEqual(self.payout().status, PayoutRequest.Status.IN_REVIEW)

    def test_opinion_is_the_existing_review(self):
        self.request_payout()
        self.opinion(self.l1, 4, 'Explica bien')
        review = Review.objects.get(session=self.session, reviewer=self.l1)
        self.assertEqual((review.rating, review.comment, review.tutor), (4, 'Explica bien', self.tutor))
        self.assertEqual(Review.objects.filter(session=self.session).count(), 1)

    def test_review_route_also_counts_and_is_picked_up_by_advance_all(self):
        self.request_payout()
        self.client.force_authenticate(self.l1)
        self.client.post(f'/api/sessions/{self.session.pk}/review/', {'rating': 5}, format='json')
        self.client.force_authenticate(self.l2)
        self.client.post(f'/api/sessions/{self.session.pk}/review/', {'rating': 5}, format='json')
        self.assertEqual(self.payout().status, PayoutRequest.Status.PENDING_OPINIONS)
        self.assertEqual(payouts.advance_all(), 1)
        self.assertEqual(self.payout().status, PayoutRequest.Status.IN_REVIEW)

    def test_opinions_given_before_the_request_put_it_straight_in_review(self):
        self.opinion(self.l1)
        self.opinion(self.l2)
        self.request_payout()
        self.assertEqual(self.payout().status, PayoutRequest.Status.IN_REVIEW)

    def test_a_learner_who_did_not_pay_is_not_required(self):
        self.request_payout()
        Payment.objects.filter(payer=self.l2).update(status=Payment.Status.DECLINED)
        self.assertEqual(self.payout().status, PayoutRequest.Status.PENDING_OPINIONS)
        self.opinion(self.l1)
        self.assertEqual(self.payout().status, PayoutRequest.Status.IN_REVIEW)

    def test_only_learners_can_give_an_opinion(self):
        r = self.opinion(self.tutor)
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.data['code'], 'NOT_LEARNER')

    def test_rating_and_duplicate_rules_are_the_reviews_ones(self):
        self.assertEqual(self.opinion(self.l1, rating=9).status_code, 400)
        self.assertEqual(self.opinion(self.l1, rating=3).status_code, 201)
        self.assertEqual(self.opinion(self.l1, rating=4).data['code'], 'ALREADY_REVIEWED')


class NotificationAndEmailTests(PayoutBase):
    def test_each_state_change_notifies_the_tutor_in_app_and_queues_an_email(self):
        self.request_payout()
        self.opinion(self.l1)
        self.opinion(self.l2)
        payout = self.payout()
        payouts.approve(self.admin, payout.pk)
        payouts.mark_sent(self.admin, payout.pk, timezone.localdate(), 'NEQUI-0001')
        kinds = list(InAppNotification.objects.filter(recipient=self.tutor, kind__startswith='PAYOUT_').order_by('id')
                     .values_list('kind', flat=True))
        self.assertEqual(kinds, ['PAYOUT_RECEIVED', 'PAYOUT_IN_REVIEW', 'PAYOUT_APPROVED', 'PAYOUT_SENT'])
        emails = PayoutEmail.objects.filter(recipient=self.tutor).order_by('id')
        self.assertEqual(emails.count(), 4)
        self.assertTrue(all(e.status == PayoutEmail.Status.PENDING for e in emails))
        self.assertIn('NEQUI-0001', emails.last().body)
        self.assertIn('$50.000 COP', emails.last().body)

    def test_learners_are_asked_for_their_opinion_in_app_and_by_email(self):
        self.request_payout()
        for learner in (self.l1, self.l2):
            self.assertTrue(InAppNotification.objects.filter(recipient=learner, kind='OPINION_REQUESTED').exists())
            self.assertTrue(PayoutEmail.objects.filter(recipient=learner).exists())

    def test_rejection_notice_carries_the_reason(self):
        self.request_payout()
        self.opinion(self.l1)
        self.opinion(self.l2)
        payouts.reject(self.admin, self.payout().pk, 'Las fotos no muestran la práctica.')
        note = InAppNotification.objects.get(recipient=self.tutor, kind='PAYOUT_REJECTED')
        self.assertIn('Las fotos no muestran la práctica.', note.body)
        self.assertIn('Las fotos no muestran la práctica.', PayoutEmail.objects.get(recipient=self.tutor, subject__startswith='Tu solicitud de pago fue rechazada').body)

    def test_same_state_is_never_notified_twice(self):
        self.request_payout()
        payout = self.payout()
        payout_outbox.enqueue(payout, self.tutor, 'x', 'y', f'payout:{payout.pk}:PENDING_OPINIONS:{self.tutor.pk}')
        self.assertEqual(PayoutEmail.objects.filter(recipient=self.tutor, dedupe_key__startswith=f'payout:{payout.pk}:PENDING_OPINIONS').count(), 1)

    def test_no_email_for_demo_accounts(self):
        demo = testing.account('demo.tutor@unal.edu.co', 'Demo')
        self.request_payout()
        self.assertIsNone(payout_outbox.enqueue(self.payout(), demo, 's', 'b', 'demo-key'))
        self.assertFalse(PayoutEmail.objects.filter(recipient=demo).exists())


class EmailDeliveryTests(PayoutBase):
    def setUp(self):
        super().setUp()
        self.request_payout()
        self.assertGreater(PayoutEmail.objects.count(), 0)

    @override_settings(**GMAIL)
    def test_sends_queued_emails_and_marks_them(self):
        sender = FakeSender()
        report = payout_outbox.deliver_due(sender=sender)
        self.assertEqual(report['sent'], PayoutEmail.objects.count())
        self.assertTrue(all(e.status == PayoutEmail.Status.SENT for e in PayoutEmail.objects.all()))
        self.assertEqual(sender.sent[0][0], self.tutor.email)

    @override_settings(**GMAIL)
    def test_retryable_failure_waits_and_gives_up_after_the_limit(self):
        err = gmail.GmailError('Gmail no respondió', retryable=True)
        report = payout_outbox.deliver_due(sender=FakeSender(errors=[err] * 1000))
        self.assertEqual(report['retry'], PayoutEmail.objects.count())
        first = PayoutEmail.objects.first()
        self.assertEqual((first.status, first.attempts), (PayoutEmail.Status.PENDING, 1))
        for _ in range(payout_outbox.MAX_ATTEMPTS):
            payout_outbox.deliver_due(sender=FakeSender(errors=[err] * 1000), now=timezone.now() + timedelta(days=1))
        first.refresh_from_db()
        self.assertEqual(first.status, PayoutEmail.Status.FAILED)

    @override_settings(**GMAIL)
    def test_auth_error_stops_the_run_without_spending_attempts(self):
        report = payout_outbox.deliver_due(sender=FakeSender(errors=[gmail.GmailAuthError('token revocado')]))
        self.assertFalse(report['configured'])
        self.assertTrue(all(e.attempts == 0 and e.status == PayoutEmail.Status.PENDING for e in PayoutEmail.objects.all()))

    def test_without_gmail_credentials_nothing_is_sent(self):
        with override_settings(GMAIL_SENDER='', GMAIL_CLIENT_ID='', GMAIL_CLIENT_SECRET='', GMAIL_REFRESH_TOKEN=''):
            report = payout_outbox.deliver_due(sender=FakeSender())
        self.assertFalse(report['configured'])
        self.assertEqual(report['waiting'], PayoutEmail.objects.count())

    def test_command_reports_and_advances_requests(self):
        out = StringIO()
        with override_settings(GMAIL_SENDER='', GMAIL_CLIENT_ID='', GMAIL_CLIENT_SECRET='', GMAIL_REFRESH_TOKEN=''):
            call_command('send_payout_emails', stdout=out)
        self.assertIn('Gmail sin configurar', out.getvalue())


class ApprovalTests(PayoutBase):
    def setUp(self):
        super().setUp()
        self.request_payout()
        self.opinion(self.l1)
        self.opinion(self.l2)

    def test_approve_then_send_with_date_and_reference(self):
        payouts.approve(self.admin, self.payout().pk)
        self.assertEqual(self.payout().status, PayoutRequest.Status.APPROVED)
        self.assertEqual(self.payout().reviewed_by, self.admin)
        payouts.mark_sent(self.admin, self.payout().pk, timezone.localdate(), 'TRF-778812')
        payout = self.payout()
        self.assertEqual((payout.status, payout.transfer_reference, payout.sent_on), (
            PayoutRequest.Status.SENT, 'TRF-778812', timezone.localdate()))
        self.assertEqual(payout.sent_by, self.admin)
        actions = set(AdminAuditLog.objects.values_list('action', flat=True))
        self.assertTrue({'PAYOUT_APPROVED', 'PAYOUT_SENT'} <= actions)

    def test_reject_needs_a_reason_and_only_works_in_review(self):
        with self.assertRaises(DomainError) as short:
            payouts.reject(self.admin, self.payout().pk, 'no')
        self.assertEqual(short.exception.code, 'REASON_REQUIRED')
        payouts.reject(self.admin, self.payout().pk, 'Falta la foto de la práctica.')
        self.assertEqual(self.payout().status, PayoutRequest.Status.REJECTED)
        with self.assertRaises(DomainError) as again:
            payouts.approve(self.admin, self.payout().pk)
        self.assertEqual(again.exception.code, 'STATE')

    def test_cannot_send_before_approval(self):
        with self.assertRaises(DomainError) as ctx:
            payouts.mark_sent(self.admin, self.payout().pk, timezone.localdate(), 'REF-1')
        self.assertEqual(ctx.exception.code, 'STATE')

    def test_send_needs_reference_and_a_date_not_in_the_future(self):
        payouts.approve(self.admin, self.payout().pk)
        with self.assertRaises(DomainError) as no_ref:
            payouts.mark_sent(self.admin, self.payout().pk, timezone.localdate(), '  ')
        self.assertEqual(no_ref.exception.code, 'REFERENCE_REQUIRED')
        with self.assertRaises(DomainError) as future:
            payouts.mark_sent(self.admin, self.payout().pk, timezone.localdate() + timedelta(days=2), 'REF-1')
        self.assertEqual(future.exception.code, 'FUTURE_DATE')
        self.assertEqual(self.payout().status, PayoutRequest.Status.APPROVED)

    def test_approval_is_blocked_if_the_collected_amount_changed(self):
        Payment.objects.filter(payer=self.l2).update(amount_in_cents=100)
        with self.assertRaises(DomainError) as ctx:
            payouts.approve(self.admin, self.payout().pk)
        self.assertEqual(ctx.exception.code, 'AMOUNT_CHANGED')

    def test_a_refunded_payment_stops_counting_for_the_amount(self):
        Payment.objects.filter(payer=self.l2).update(refund_status=Payment.Refund.REFUNDED)
        self.assertEqual(payouts.collected_pesos(self.session), 25000)

    def test_refunded_after_approval_cannot_be_marked_sent(self):
        payouts.approve(self.admin, self.payout().pk)
        Payment.objects.filter(payer=self.l2).update(refund_status=Payment.Refund.REFUNDED)
        with self.assertRaises(DomainError) as ctx:
            payouts.mark_sent(self.admin, self.payout().pk, timezone.localdate(), 'TRF-REFUND')
        self.assertEqual(ctx.exception.code, 'CHARGE_CHANGED')
        payout = self.payout()
        self.assertEqual((payout.status, payout.sent_on, payout.transfer_reference), (PayoutRequest.Status.APPROVED, None, ''))
        self.assertFalse(AdminAuditLog.objects.filter(action='PAYOUT_SENT').exists())

    def test_voided_after_approval_cannot_be_marked_sent(self):
        payouts.approve(self.admin, self.payout().pk)
        Payment.objects.filter(payer=self.l1).update(status=Payment.Status.VOIDED)
        with self.assertRaises(DomainError) as ctx:
            payouts.mark_sent(self.admin, self.payout().pk, timezone.localdate(), 'TRF-VOID')
        self.assertEqual(ctx.exception.code, 'CHARGE_CHANGED')
        self.assertEqual(self.payout().status, PayoutRequest.Status.APPROVED)

    def test_the_admin_form_preview_refuses_a_changed_charge(self):
        payouts.approve(self.admin, self.payout().pk)
        Payment.objects.filter(payer=self.l2).update(status=Payment.Status.VOIDED)
        with self.assertRaises(DomainError) as ctx:
            payouts.check_decision(self.payout(), 'mark_sent', sent_on=timezone.localdate(), reference='REF-PREVIEW')
        self.assertEqual(ctx.exception.code, 'CHARGE_CHANGED')

    def test_marking_sent_still_works_when_the_charge_is_intact(self):
        payouts.approve(self.admin, self.payout().pk)
        payouts.mark_sent(self.admin, self.payout().pk, timezone.localdate(), 'TRF-OK-1')
        self.assertEqual(self.payout().status, PayoutRequest.Status.SENT)


class AdminPanelTests(PayoutBase):
    def setUp(self):
        super().setUp()
        self.staff = testing.account('staff@unal.edu.co', 'Staff', is_staff=True, is_superuser=True)
        self.request_payout()
        self.opinion(self.l1)
        self.opinion(self.l2)
        self.client.force_login(self.staff)

    def change_url(self):
        return f'/admin/payments/payoutrequest/{self.payout().pk}/change/'

    def test_panel_lists_evidence_and_the_decision_form(self):
        r = self.client.get(self.change_url())
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'practica.jpg')
        self.assertContains(r, 'Decisión del administrador')

    def test_approve_from_the_panel(self):
        r = self.client.post(self.change_url(), {'decision': 'approve', 'decision_reason': '', 'decision_sent_on': '',
                                                 'decision_reference': ''})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.payout().status, PayoutRequest.Status.APPROVED)

    def test_reject_without_reason_shows_error_and_changes_nothing(self):
        r = self.client.post(self.change_url(), {'decision': 'reject', 'decision_reason': 'corto'})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.payout().status, PayoutRequest.Status.IN_REVIEW)

    def test_mark_sent_from_the_panel_stores_date_and_reference(self):
        payouts.approve(self.admin, self.payout().pk)
        r = self.client.post(self.change_url(), {'decision': 'mark_sent', 'decision_sent_on': timezone.localdate().isoformat(),
                                                 'decision_reference': 'PSE-55421'})
        self.assertEqual(r.status_code, 302)
        self.assertEqual((self.payout().status, self.payout().transfer_reference), (PayoutRequest.Status.SENT, 'PSE-55421'))

    def test_evidence_download_is_for_staff_only(self):
        ev = PayoutEvidence.objects.get()
        url = f'/admin/payments/payoutrequest/{self.payout().pk}/evidence/{ev.pk}/'
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r['Content-Type'], 'image/jpeg')
        self.assertIn('attachment', r['Content-Disposition'])
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 302)


class AdminApiTests(PayoutBase):
    """La API de administración: la usa el panel de React. Mismas reglas que el admin de Django."""

    def setUp(self):
        super().setUp()
        self.request_payout()
        self.opinion(self.l1)
        self.opinion(self.l2)
        self.client.force_authenticate(self.admin)

    def call(self, method, path, data=None):
        return getattr(self.client, method)(f'/api/admin/payments/payouts/{path}', data, format='json')

    def test_only_platform_admins_can_use_the_api(self):
        self.client.force_authenticate(self.tutor)
        self.assertEqual(self.call('get', '').status_code, 403)
        self.client.force_authenticate(None)
        self.assertEqual(self.call('get', '').status_code, 401)

    def test_list_shows_tutor_evidence_and_reviewers_and_filters_by_status(self):
        r = self.call('get', '')
        self.assertEqual(r.status_code, 200)
        row = r.data[0]
        self.assertEqual((row['status'], row['tutor_name'], row['tutor_email']), ('IN_REVIEW', 'Tutora Uno', 'tutora@unal.edu.co'))
        self.assertEqual((row['expected_count'], row['received_count'], row['amount'], row['tutor_amount']),
                         (2, 2, 50000, 35000))
        self.assertEqual(row['evidences'][0]['original_name'], 'practica.jpg')
        self.assertEqual(self.call('get', '?status=SENT').data, [])
        self.assertEqual(self.call('get', '?status=NOPE').status_code, 400)

    def test_approve_then_mark_sent_with_date_and_reference(self):
        pk = self.payout().pk
        r = self.call('post', f'{pk}/approve/')
        self.assertEqual((r.status_code, r.data['status'], r.data['reviewed_by']), (200, 'APPROVED', self.admin.full_name))
        r = self.call('post', f'{pk}/mark-sent/', {'sent_on': 'no-es-fecha', 'reference': 'PSE-1'})
        self.assertEqual((r.status_code, r.data['code']), (400, 'DATE_REQUIRED'))
        r = self.call('post', f'{pk}/mark-sent/', {'sent_on': timezone.localdate().isoformat(), 'reference': 'PSE-55421'})
        self.assertEqual((r.status_code, r.data['status'], r.data['transfer_reference'], r.data['sent_by']),
                         (200, 'SENT', 'PSE-55421', self.admin.full_name))

    def test_reject_needs_a_reason_and_keeps_the_request_in_review(self):
        pk = self.payout().pk
        r = self.call('post', f'{pk}/reject/', {'reason': 'corto'})
        self.assertEqual((r.status_code, r.data['code']), (400, 'REASON_REQUIRED'))
        self.assertEqual(self.payout().status, PayoutRequest.Status.IN_REVIEW)
        r = self.call('post', f'{pk}/reject/', {'reason': 'Faltan fotos de la práctica completa.'})
        self.assertEqual((r.status_code, r.data['status']), (200, 'REJECTED'))

    def test_cannot_decide_twice(self):
        pk = self.payout().pk
        self.call('post', f'{pk}/approve/')
        self.assertEqual(self.call('post', f'{pk}/approve/').status_code, 409)

    def test_evidence_download_is_for_admins_only(self):
        pk, ev = self.payout().pk, PayoutEvidence.objects.get()
        r = self.call('get', f'{pk}/evidence/{ev.pk}/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r['Content-Type'], 'image/jpeg')
        self.assertIn('attachment', r['Content-Disposition'])
        self.client.force_authenticate(self.l1)
        self.assertEqual(self.call('get', f'{pk}/evidence/{ev.pk}/').status_code, 403)


class ApiPermissionsTests(PayoutBase):
    def test_anonymous_users_get_401(self):
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(f'/api/payments/payouts/sessions/{self.session.pk}/').status_code, 401)


class NoSecretsInExampleTests(APITestCase):
    def test_mcp_example_has_only_placeholders_for_wompi_keys(self):
        path = Path(settings.BASE_DIR).parent / '.mcp.json.example'
        data = json.loads(path.read_text(encoding='utf-8'))
        env = data['mcpServers']['wompi']['env']
        self.assertEqual(data['mcpServers']['wompi']['args'][-1], '@codespar/mcp-wompi')
        for name, value in env.items():
            self.assertTrue(value in ('', f'${{{name}}}'), f'{name} debe ser vacío o una referencia ${{NOMBRE}}')
        self.assertIn('WOMPI_PRIVATE_KEY', env)


class TutorShareTests(PayoutBase):
    """Reparto 70/30: el tutor recibe el 70 % de lo cobrado a los aprendices, redondeado hacia abajo a pesos."""

    def test_formula_takes_70_percent_rounded_down_to_whole_pesos(self):
        self.assertEqual(TUTOR_SHARE_PERCENT, 70)
        self.assertEqual(payouts.tutor_share(20000), 14000)
        self.assertEqual(payouts.tutor_share(15000), 10500)
        self.assertEqual(payouts.tutor_share(50000), 35000)
        self.assertEqual(payouts.tutor_share(14999), 10499)  # 10.499,3 → 10.499: nunca se paga más del 70 %
        self.assertEqual(payouts.tutor_share(15001), 10500)  # 10.500,7 → 10.500

    def test_request_for_20000_pays_the_tutor_14000(self):
        # Un solo aprendiz pagó $20.000: se quita el pago del otro y se ajusta el del que queda.
        Payment.objects.filter(session=self.session, payer=self.l2).delete()
        Payment.objects.filter(session=self.session, payer=self.l1).update(amount_in_cents=2000000)
        r = self.request_payout()
        self.assertEqual(r.status_code, 201, r.data)
        payout = self.payout()
        self.assertEqual((payout.amount, payout.tutor_amount), (20000, 14000))
        self.assertEqual((r.data['payout']['amount'], r.data['payout']['tutor_amount']), (20000, 14000))

