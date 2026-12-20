"""Volumen y variedad de los datos demo: cuentas, publicaciones, cupos, BR-10, idempotencia y desactivado.

Corre con: python manage.py test tutoring
"""
from datetime import timedelta

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone

from accounts.models import Account
from payments.models import Payment
from reviews.models import Review
from tutoring import synthetic
from tutoring.models import Post, PostResponse, SessionParticipant, TutoringSession

CAMILO = synthetic.CAMILO_EMAIL
AREAS = {'Académico', 'Artístico', 'Deportivo'}


class SeedVolumeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        # Con Camilo presente, el seed lo enriquece; así se prueban todas las cifras de la meta.
        Account.objects.create(username=CAMILO, email=CAMILO, full_name='Camilo', is_admin=True, is_local_admin=True)
        synthetic.enable()

    def setUp(self):
        cache.clear()

    def demo_accounts(self):
        return Account.objects.filter(email__startswith='demo.')

    def demo_posts(self):
        return Post.objects.filter(author__email__startswith='demo.')

    def camilo(self):
        return Account.objects.get(email=CAMILO)

    def learners_of(self, post):
        return SessionParticipant.objects.filter(session__post=post, role=SessionParticipant.Role.LEARNER).count()

    def test_forty_demo_accounts(self):
        self.assertEqual(self.demo_accounts().count(), 40)

    def test_accounts_have_varied_faculties_programs_and_valid_semesters(self):
        accounts = self.demo_accounts()
        self.assertGreaterEqual(len(set(accounts.values_list('faculty', flat=True))), 5)
        self.assertGreaterEqual(len(set(accounts.values_list('program', flat=True))), 10)
        for account in accounts:
            self.assertTrue(account.program)
            self.assertIsNotNone(account.semester)
            self.assertTrue(1 <= account.semester <= 20)

    def test_tutors_cover_academic_artistic_and_sport_subjects(self):
        areas = set(Account.objects.filter(email__startswith='demo.', tutor_profile__active=True)
                    .values_list('tutor_profile__subjects__category__name', flat=True))
        self.assertTrue(AREAS <= areas)
        self.assertGreaterEqual(Account.objects.filter(email__startswith='demo.', tutor_profile__active=True).count(), 8)

    def test_eighty_three_demo_posts(self):
        self.assertEqual(self.demo_posts().count(), 83)

    def test_generated_sessions_have_reviews_and_payments(self):
        completed = TutoringSession.objects.filter(status=TutoringSession.Status.COMPLETED,
                                                   post__author__email__startswith='demo.')
        self.assertGreaterEqual(completed.count(), 15)
        self.assertTrue(Review.objects.filter(session__in=completed).exists())
        self.assertTrue(Review.objects.filter(status=Review.Status.HIDDEN).exists())
        self.assertFalse(Review.objects.exclude(session__status=TutoringSession.Status.COMPLETED).exists())
        for review in Review.objects.all():
            self.assertTrue(SessionParticipant.objects.filter(
                session=review.session, account=review.reviewer, role=SessionParticipant.Role.LEARNER).exists())
            self.assertTrue(SessionParticipant.objects.filter(
                session=review.session, account=review.tutor, role=SessionParticipant.Role.TUTOR).exists())
        for status in (Payment.Status.APPROVED, Payment.Status.PENDING, Payment.Status.DECLINED):
            self.assertTrue(Payment.objects.filter(status=status).exists(), status)
        self.assertTrue(Payment.objects.filter(refund_status=Payment.Refund.REFUNDED).exists())
        self.assertFalse(Payment.objects.filter(payer__email__startswith='demo.', amount_in_cents__lte=0).exists())
        for payment in Payment.objects.filter(status=Payment.Status.APPROVED):
            self.assertTrue(TutoringSession.objects.filter(pk=payment.session_id, participants__account=payment.payer).exists())

    def test_open_future_posts_cover_three_areas_and_both_types(self):
        open_future = self.demo_posts().filter(status=Post.Status.OPEN, starts_at__gt=timezone.now())
        self.assertTrue(AREAS <= set(open_future.values_list('subject__category__name', flat=True)))
        self.assertEqual(set(open_future.values_list('type', flat=True)), {'REQUEST', 'OFFER'})
        self.assertGreaterEqual(open_future.count(), 15)

    def test_dates_are_relative_to_activation(self):
        now = timezone.now()
        for post in self.demo_posts().filter(status=Post.Status.OPEN):
            self.assertGreater(post.starts_at, now)
            self.assertLessEqual(post.starts_at, now + timedelta(days=30))
        for post in self.demo_posts().filter(sessions__status=TutoringSession.Status.COMPLETED).distinct():
            self.assertLess(post.starts_at, now)
            self.assertGreaterEqual(post.starts_at, now - timedelta(days=30))

    def test_prices_and_places_vary(self):
        posts = self.demo_posts()
        self.assertGreaterEqual(len(set(posts.values_list('price', flat=True))), 8)
        in_person = posts.filter(modality=Post.Modality.IN_PERSON)
        self.assertGreaterEqual(len(set(in_person.values_list('place', flat=True))), 8)
        self.assertFalse(in_person.filter(place='').exists())
        self.assertFalse(posts.filter(modality=Post.Modality.VIRTUAL).exclude(place='').exists())

    def test_no_post_has_more_learners_than_capacity(self):
        for post in Post.objects.all():
            self.assertLessEqual(self.learners_of(post), post.capacity, post.title)

    def test_full_posts_are_filled_to_capacity(self):
        for post in Post.objects.filter(status=Post.Status.FULL):
            self.assertGreaterEqual(self.learners_of(post), post.capacity, post.title)

    def test_partial_offers_are_open_with_seats_left(self):
        partial = [p for p in Post.objects.filter(type=Post.Type.OFFER, status=Post.Status.OPEN)
                   if 0 < self.learners_of(p) < p.capacity]
        self.assertGreaterEqual(len(partial), 4)

    def test_pending_applications_in_both_directions(self):
        pending_on_demo = PostResponse.objects.filter(status=PostResponse.Status.PENDING,
                                                      responder__email__startswith='demo.')
        self.assertGreaterEqual(pending_on_demo.count(), 3)
        self.assertGreaterEqual(PostResponse.objects.filter(responder=self.camilo(),
                                                            status=PostResponse.Status.PENDING).count(), 2)
        self.assertGreaterEqual(PostResponse.objects.filter(post__author=self.camilo(),
                                                            status=PostResponse.Status.PENDING).count(), 2)

    def test_no_scheduled_session_overlaps_for_anyone(self):
        """BR-10 sobre todo el seed: nadie tiene dos tutorías programadas que se crucen."""
        for account in Account.objects.all():
            spans = sorted(
                (s.post.starts_at, s.post.ends_at) for s in TutoringSession.objects.filter(
                    status=TutoringSession.Status.SCHEDULED, participants__account=account))
            for (_, end), (start, _) in zip(spans, spans[1:]):
                self.assertLessEqual(end, start, f'Cruce de tutorías para {account.email}')

    def test_camilo_has_four_completed_tutorings_and_two_to_three_scheduled(self):
        camilo = self.camilo()
        completed_as_tutor = TutoringSession.objects.filter(
            status=TutoringSession.Status.COMPLETED, participants__account=camilo,
            participants__role=SessionParticipant.Role.TUTOR).count()
        self.assertEqual(completed_as_tutor, 4)
        scheduled = TutoringSession.objects.filter(status=TutoringSession.Status.SCHEDULED,
                                                   participants__account=camilo).count()
        self.assertTrue(2 <= scheduled <= 3)

    def test_camilo_has_exactly_three_open_posts_of_his_own(self):
        self.assertEqual(Post.objects.filter(author=self.camilo(), status=Post.Status.OPEN).count(), 3)

    def test_valeria_history_is_on_par_with_camilo(self):
        valeria = Account.objects.get(email='demo.vrojas@unal.edu.co')
        def total(account):
            return TutoringSession.objects.filter(participants__account=account).exclude(
                status=TutoringSession.Status.CANCELLED).count()
        completed_as_tutor = TutoringSession.objects.filter(
            status=TutoringSession.Status.COMPLETED, participants__account=valeria,
            participants__role=SessionParticipant.Role.TUTOR).count()
        self.assertGreaterEqual(completed_as_tutor, 4)
        self.assertLessEqual(abs(total(valeria) - total(self.camilo())), 3)

    def test_enabling_twice_gives_the_same_counts(self):
        def snapshot():
            return {
                'accounts': self.demo_accounts().count(),
                'posts': self.demo_posts().count(),
                'sessions': TutoringSession.objects.filter(participants__account__email__startswith='demo.').count(),
                'responses': PostResponse.objects.filter(responder__email__startswith='demo.').count(),
                'camilo_posts': Post.objects.filter(author=self.camilo()).count(),
                'camilo_sessions': TutoringSession.objects.filter(participants__account=self.camilo()).count(),
            }
        first = snapshot()
        synthetic.enable()
        self.assertEqual(snapshot(), first)
        self.assertEqual(first['accounts'], 40)
        self.assertEqual(first['posts'], 83)

    def test_disabling_keeps_camilo_account_admin_and_profile_but_removes_his_artifacts(self):
        synthetic.disable()
        camilo = Account.objects.get(email=CAMILO)
        self.assertTrue(camilo.is_admin)
        self.assertTrue(camilo.tutor_profile.active)
        self.assertEqual(Post.objects.filter(author=camilo).count(), 0)
        self.assertEqual(PostResponse.objects.filter(responder=camilo).count(), 0)
        self.assertEqual(TutoringSession.objects.filter(participants__account=camilo).count(), 0)
        self.assertEqual(self.demo_accounts().count(), 0)
        self.assertEqual(Post.objects.filter(author__email__startswith='demo.').count(), 0)
