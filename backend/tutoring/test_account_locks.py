"""Bloqueo pesimista de cuentas (lock_accounts) y su orden de uso en los servicios.

SQLite ignora select_for_update, así que estas pruebas no simulan concurrencia. Comprueban
el orden de las consultas de bloqueo (ascendente por id), que el bloqueo ocurre antes de
assert_free y que la Post se bloquea antes que las cuentas.

Corre con: python manage.py test tutoring
"""
import re
from datetime import timedelta
from unittest import mock

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from accounts.availability import slot_for
from accounts.models import Account, TutorProfile
from catalog.models import Category, Subject
from tutoring import services
from tutoring.models import Post, PostResponse

LOCKED_ID = re.compile(r'"accounts_account"\."id" = (\d+)')
POST_ROW = re.compile(r'"tutoring_post"\."id" = (\d+)')


def make_account(user: str, tutor_of: list[Subject] | None = None) -> Account:
    email = f'{user}@unal.edu.co'
    account = Account.objects.create(username=email, email=email, full_name=user.title())
    if tutor_of is not None:
        profile = TutorProfile.objects.create(approval_status='APPROVED', account=account, active=True)
        profile.subjects.set(tutor_of)
    return account


class LockAccountsTests(TestCase):
    def setUp(self):
        self.a = make_account('ana')
        self.b = make_account('beto')
        self.c = make_account('caro')

    def locked_ids(self, captured) -> list[int]:
        return [int(m.group(1)) for q in captured.captured_queries for m in LOCKED_ID.finditer(q['sql'])]

    def test_locks_in_ascending_id_whatever_the_argument_order(self):
        with CaptureQueriesContext(connection) as captured, self.assertNumQueries(3):
            services.lock_accounts(self.c, self.a, self.b)
        self.assertEqual(self.locked_ids(captured), sorted([self.a.pk, self.b.pk, self.c.pk]))

    def test_each_account_is_locked_once_even_if_repeated(self):
        with CaptureQueriesContext(connection) as captured, self.assertNumQueries(2):
            services.lock_accounts(self.b, self.a, self.b, self.a)
        self.assertEqual(self.locked_ids(captured), sorted([self.a.pk, self.b.pk]))

    def test_no_accounts_no_queries(self):
        with self.assertNumQueries(0):
            services.lock_accounts()


class LockUsageOrderTests(TestCase):
    """Las operaciones de agenda bloquean las cuentas antes de assert_free, y la Post antes."""

    def setUp(self):
        self.subject = Subject.objects.create(category=Category.objects.create(name='Académico'), name='Cálculo')
        self.learner = make_account('ana')
        self.tutor = make_account('beto', tutor_of=[self.subject])
        # Hora fija: si se corre de noche, la franja cruzaría medianoche y violaría slot_end_after_start.
        self.start = (timezone.now() + timedelta(days=2)).replace(hour=10, minute=0, second=0, microsecond=0)
        self.end = self.start + timedelta(hours=2)
        slot_for(self.tutor.tutor_profile, self.start - timedelta(hours=1), self.end + timedelta(hours=1)).save()

    def recorder(self):
        """Envuelve lock_accounts y assert_free para registrar el orden de llamadas."""
        events = []
        real_lock, real_free = services.lock_accounts, services.assert_free

        def lock(*accounts):
            events.append(('lock', sorted(a.pk for a in accounts)))
            return real_lock(*accounts)

        def free(account, *args, **kwargs):
            events.append(('free', account.pk))
            return real_free(account, *args, **kwargs)

        return events, mock.patch.object(services, 'lock_accounts', side_effect=lock), \
            mock.patch.object(services, 'assert_free', side_effect=free)

    def direct_request(self, author, tutor):
        return services.create_direct_request(author, tutor, {
            'subject': self.subject, 'title': 'Límites', 'description': '', 'modality': 'VIRTUAL', 'place': '',
            'price': 0, 'starts_at': self.start, 'ends_at': self.end})

    def test_answer_direct_request_locks_both_accounts_before_checking(self):
        post = self.direct_request(self.learner, self.tutor)
        events, lock_patch, free_patch = self.recorder()
        with lock_patch, free_patch:
            services.answer_direct_request(self.tutor, post.pk, True)
        expected_ids = sorted([self.learner.pk, self.tutor.pk])
        self.assertEqual(events[0], ('lock', expected_ids))
        self.assertEqual([e[0] for e in events], ['lock', 'free', 'free'])
        self.assertEqual(Post.objects.get(pk=post.pk).status, Post.Status.FULL)

    def test_create_direct_request_locks_author_before_assert_free(self):
        events, lock_patch, free_patch = self.recorder()
        with lock_patch, free_patch:
            self.direct_request(self.learner, self.tutor)
        self.assertEqual(events, [('lock', [self.learner.pk]), ('free', self.learner.pk)])

    def test_respond_to_request_locks_only_the_responder(self):
        request = services.create_post(self.learner, {
            'type': Post.Type.REQUEST, 'subject': self.subject, 'title': 'Integrales', 'description': '',
            'modality': 'VIRTUAL', 'place': '', 'price': 0, 'capacity': 1,
            'starts_at': self.start, 'ends_at': self.end})
        events, lock_patch, free_patch = self.recorder()
        with lock_patch, free_patch:
            services.respond(self.tutor, request.pk, 'Puedo explicar integrales por partes con ejemplos.')
        self.assertEqual(events, [('lock', [self.tutor.pk]), ('free', self.tutor.pk)])

    def test_accept_locks_post_then_accounts_in_id_order(self):
        request = services.create_post(self.learner, {
            'type': Post.Type.REQUEST, 'subject': self.subject, 'title': 'Integrales', 'description': '',
            'modality': 'VIRTUAL', 'place': '', 'price': 0, 'capacity': 1,
            'starts_at': self.start, 'ends_at': self.end})
        response = services.respond(self.tutor, request.pk, 'Puedo explicar integrales por partes con ejemplos.')

        events, lock_patch, free_patch = self.recorder()
        with lock_patch, free_patch, CaptureQueriesContext(connection) as captured:
            services.accept(self.learner, response.pk)

        post_locks = [i for i, q in enumerate(captured.captured_queries) if POST_ROW.search(q['sql'])]
        account_locks = [i for i, q in enumerate(captured.captured_queries) if LOCKED_ID.search(q['sql'])]
        self.assertTrue(post_locks and account_locks)
        self.assertLess(min(post_locks), min(account_locks))
        self.assertEqual(events[0], ('lock', sorted([self.learner.pk, self.tutor.pk])))
        self.assertEqual([e[0] for e in events], ['lock', 'free', 'free'])
        self.assertEqual(PostResponse.objects.get(pk=response.pk).status, PostResponse.Status.ACCEPTED)
