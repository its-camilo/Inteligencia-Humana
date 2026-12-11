"""Perfil de Camilo (cuenta real) enriquecido por seed_demo, y su desactivación.

Corre con: python manage.py test tutoring
"""
from datetime import timedelta

from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APITestCase

from accounts.models import Account, AvailabilitySlot
from catalog.models import Subject
from tutoring import synthetic
from tutoring.models import Post, PostResponse, SessionParticipant, TutoringSession

CAMILO = 'clagosm@unal.edu.co'


def real_camilo(**extra):
    return Account.objects.create(username=CAMILO, email=CAMILO, full_name='Camilo',
                                 is_admin=True, is_local_admin=True, **extra)


class CamiloProfileTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.camilo = real_camilo()

    def camilo_fresh(self):
        return Account.objects.get(pk=self.camilo.pk)

    def scheduled_as(self, role):
        return TutoringSession.objects.filter(status=TutoringSession.Status.SCHEDULED,
                                              participants__account=self.camilo, participants__role=role)

    def completed_as(self, role):
        return TutoringSession.objects.filter(status=TutoringSession.Status.COMPLETED,
                                              participants__account=self.camilo, participants__role=role)

    def test_enrichment_sets_name_faculty_and_interests(self):
        synthetic.enable()
        c = self.camilo_fresh()
        self.assertEqual(c.full_name, 'Camilo Alejandro Lagos Malaver')
        self.assertEqual(c.faculty, 'Ingeniería')
        self.assertEqual(set(c.interest_categories.values_list('name', flat=True)), {'Académico', 'Deportivo'})
        self.assertTrue(c.is_admin)

    def test_active_tutor_profile_with_full_bio_subjects_and_availability(self):
        synthetic.enable()
        profile = self.camilo_fresh().tutor_profile
        self.assertTrue(profile.active)
        self.assertGreater(len(profile.bio), 200)
        self.assertIn('Programación', set(profile.subjects.values_list('name', flat=True)))
        self.assertGreaterEqual(profile.subjects.count(), 3)
        days = {s.weekday for s in AvailabilitySlot.objects.filter(tutor_profile=profile)}
        self.assertGreaterEqual(len(days), 3)

    def test_open_future_offer_of_his_own(self):
        synthetic.enable()
        offers = Post.objects.filter(author=self.camilo, type=Post.Type.OFFER, status=Post.Status.OPEN,
                                     starts_at__gt=timezone.now())
        self.assertEqual(offers.count(), 2)  # oferta pagada y oferta gratuita de demo

    def test_four_completed_sessions_as_tutor_with_demo_learners(self):
        synthetic.enable()
        sessions = list(self.completed_as(SessionParticipant.Role.TUTOR))
        self.assertEqual(len(sessions), 4)
        for session in sessions:
            learners = session.participants.exclude(account=self.camilo)
            self.assertTrue(learners.exists())
            self.assertTrue(all(p.account.email.startswith('demo.') for p in learners))
            self.assertTrue(all(p.role == SessionParticipant.Role.LEARNER for p in learners))

    def test_one_scheduled_future_session_as_tutor(self):
        synthetic.enable()
        sessions = list(self.scheduled_as(SessionParticipant.Role.TUTOR))
        self.assertEqual(len(sessions), 1)
        self.assertGreater(sessions[0].post.starts_at, timezone.now())

    def test_learner_experience_with_a_demo_tutor(self):
        synthetic.enable()
        learned = TutoringSession.objects.filter(participants__account=self.camilo,
                                                 participants__role=SessionParticipant.Role.LEARNER)
        self.assertTrue(learned.exists())
        tutors = SessionParticipant.objects.filter(session__in=learned, role=SessionParticipant.Role.TUTOR)
        self.assertTrue(all(t.account.email.startswith('demo.') for t in tutors))

    def test_pending_application_by_camilo_on_a_demo_post(self):
        synthetic.enable()
        pending = PostResponse.objects.filter(responder=self.camilo, status=PostResponse.Status.PENDING,
                                              post__author__email__startswith='demo.')
        self.assertTrue(pending.exists())

    def test_pending_application_received_on_his_own_open_post(self):
        synthetic.enable()
        received = PostResponse.objects.filter(post__author=self.camilo, status=PostResponse.Status.PENDING)
        self.assertTrue(received.exists())

    def test_two_open_posts_of_his_own(self):
        synthetic.enable()
        open_posts = Post.objects.filter(author=self.camilo, status=Post.Status.OPEN)
        self.assertEqual(open_posts.count(), 3)  # dos ofertas y una solicitud abierta
        self.assertTrue(all(p.starts_at > timezone.now() for p in open_posts))

    def test_two_to_three_scheduled_sessions_as_tutor_or_learner(self):
        synthetic.enable()
        scheduled = TutoringSession.objects.filter(status=TutoringSession.Status.SCHEDULED,
                                                   participants__account=self.camilo)
        self.assertTrue(2 <= scheduled.count() <= 3)
        self.assertTrue(self.scheduled_as(SessionParticipant.Role.LEARNER).exists())

    def test_several_own_pending_applications(self):
        synthetic.enable()
        pending = PostResponse.objects.filter(responder=self.camilo, status=PostResponse.Status.PENDING)
        self.assertGreaterEqual(pending.count(), 2)

    def test_two_pending_applications_received_on_his_request(self):
        synthetic.enable()
        request = Post.objects.get(author=self.camilo, type=Post.Type.REQUEST, status=Post.Status.OPEN)
        self.assertEqual(request.responses.filter(status=PostResponse.Status.PENDING).count(), 2)

    def test_direct_requests_both_pending_and_accepted(self):
        synthetic.enable()
        self.assertTrue(Post.objects.filter(target_tutor=self.camilo, status=Post.Status.OPEN).exists())
        self.assertTrue(Post.objects.filter(target_tutor=self.camilo, status=Post.Status.FULL).exists())

    def test_no_scheduled_session_overlaps_for_anyone(self):
        """BR-10 sobre todo el seed: nadie tiene dos tutorías programadas que se crucen."""
        synthetic.enable()
        for account in Account.objects.all():
            spans = sorted(
                (s.post.starts_at, s.post.ends_at) for s in TutoringSession.objects.filter(
                    status=TutoringSession.Status.SCHEDULED, participants__account=account))
            for (_, end), (start, _) in zip(spans, spans[1:]):
                self.assertLessEqual(end, start, f'Cruce de tutorías para {account.email}')

    def test_enabling_twice_is_idempotent_for_camilo(self):
        def snapshot():
            return {
                'accounts': Account.objects.filter(email=CAMILO).count(),
                'posts': Post.objects.filter(author=self.camilo).count(),
                'sessions': TutoringSession.objects.filter(participants__account=self.camilo).count(),
                'responses': PostResponse.objects.filter(responder=self.camilo).count(),
                'slots': AvailabilitySlot.objects.filter(tutor_profile__account=self.camilo).count(),
                'subjects': self.camilo_fresh().tutor_profile.subjects.count(),
            }
        synthetic.enable()
        first = snapshot()
        synthetic.enable()
        self.assertEqual(snapshot(), first)
        self.assertEqual(first['accounts'], 1)

    def test_missing_camilo_is_not_created(self):
        self.camilo.delete()
        synthetic.enable()
        self.assertFalse(Account.objects.filter(email=CAMILO).exists())
        self.assertGreater(Account.objects.filter(email__startswith='demo.').count(), 0)

    def test_disabling_keeps_camilo_account_profile_and_admin_flag(self):
        synthetic.enable()
        before = self.camilo_fresh()
        slots_before = AvailabilitySlot.objects.filter(tutor_profile__account=self.camilo).count()

        synthetic.disable()

        after = self.camilo_fresh()
        self.assertEqual(after.email, CAMILO)
        self.assertTrue(after.is_active)
        self.assertTrue(after.is_admin)
        self.assertEqual(after.full_name, before.full_name)
        self.assertEqual(after.faculty, before.faculty)
        profile = after.tutor_profile
        self.assertTrue(profile.active)
        self.assertEqual(profile.bio, before.tutor_profile.bio)
        self.assertEqual(profile.subjects.count(), 4)
        self.assertEqual(AvailabilitySlot.objects.filter(tutor_profile__account=self.camilo).count(), slots_before)

    def test_disabling_removes_only_camilo_seeded_posts_and_demo_artifacts(self):
        synthetic.enable()
        synthetic.disable()
        self.assertFalse(Post.objects.filter(author=self.camilo).exists())
        self.assertFalse(PostResponse.objects.filter(responder=self.camilo).exists())
        self.assertFalse(TutoringSession.objects.filter(participants__account=self.camilo).exists())
        self.assertFalse(Account.objects.filter(email__startswith='demo.').exists())

    def test_disabling_keeps_camilo_real_posts(self):
        synthetic.enable()
        start = timezone.now() + timedelta(days=30)
        real_post = Post.objects.create(author=self.camilo, type=Post.Type.REQUEST,
                                        subject=Subject.objects.get(name='Programación'),
                                        title='Pedido real de Camilo', modality='VIRTUAL', price=1000,
                                        starts_at=start, ends_at=start + timedelta(hours=1))
        synthetic.disable()
        self.assertTrue(Post.objects.filter(pk=real_post.pk).exists())
