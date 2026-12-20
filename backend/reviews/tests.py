"""Reseñas y su moderación. Corre con: python manage.py test reviews"""
from django.core.cache import cache
from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APITestCase

from accounts.models import AdminAuditLog
from config import testing
from tutoring import lifecycle
from tutoring.models import AttendanceReport, TutoringSession

from .models import Review


def completed_session(tutor, learner, days=3, hour=10):
    session = testing.scheduled_session(tutor, learner, days=days, hour=hour)
    testing.move_to_past(session)
    lifecycle.complete_due_sessions()
    session.refresh_from_db()
    assert session.status == TutoringSession.Status.COMPLETED
    return session


class Base(APITestCase):
    def setUp(self):
        cache.clear()
        self.tutor = testing.tutor('tutor@unal.edu.co', name='Tutora Uno')
        self.learner = testing.account('aprendiz@unal.edu.co', 'Aprendiz Uno Pérez')
        self.other = testing.account('otro@unal.edu.co', 'Otro Estudiante')
        self.admin = testing.account('admin@unal.edu.co', 'Admin', is_admin=True, is_local_admin=True)
        self.session = completed_session(self.tutor, self.learner)

    def review(self, user, rating=5, comment='Muy clara', session=None):
        self.client.force_authenticate(user)
        return self.client.post(f'/api/sessions/{(session or self.session).pk}/review/',
                                {'rating': rating, 'comment': comment}, format='json')

    def tutor_card(self):
        self.client.force_authenticate(None)
        cache.clear()
        return self.client.get(f'/api/accounts/{self.tutor.pk}/').data


class CreateReviewTests(Base):
    def test_learner_reviews_a_completed_session(self):
        r = self.review(self.learner, 4, 'Explica bien')
        self.assertEqual(r.status_code, 201)
        self.assertEqual((r.data['rating'], r.data['comment'], r.data['status']), (4, 'Explica bien', 'VISIBLE'))
        review = Review.objects.get()
        self.assertEqual((review.tutor, review.reviewer, review.session), (self.tutor, self.learner, self.session))

    def test_comment_is_optional(self):
        self.assertEqual(self.review(self.learner, 5, '').status_code, 201)

    def test_cannot_review_before_the_session_is_done(self):
        upcoming = testing.scheduled_session(self.tutor, self.other, days=5, hour=14)
        r = self.review(self.other, 5, session=upcoming)
        self.assertEqual((r.status_code, r.data['code']), (409, 'NOT_COMPLETED'))

    def test_cannot_review_a_cancelled_session(self):
        TutoringSession.objects.filter(pk=self.session.pk).update(status=TutoringSession.Status.CANCELLED)
        self.assertEqual(self.review(self.learner).status_code, 409)

    def test_tutor_cannot_review_themselves_or_the_learner(self):
        r = self.review(self.tutor)
        self.assertEqual((r.status_code, r.data['code']), (403, 'NOT_LEARNER'))

    def test_outsider_cannot_review(self):
        self.assertEqual(self.review(self.other).status_code, 403)

    def test_only_one_review_per_session(self):
        self.assertEqual(self.review(self.learner).status_code, 201)
        r = self.review(self.learner, 1)
        self.assertEqual((r.status_code, r.data['code']), (409, 'ALREADY_REVIEWED'))
        self.assertEqual(Review.objects.count(), 1)

    def test_rating_must_be_an_integer_from_1_to_5(self):
        for bad in (0, 6, -1, 'mucho', None, 3.5):
            self.assertEqual(self.review(self.learner, bad).status_code, 400, bad)
        self.assertEqual(Review.objects.count(), 0)

    def test_requires_login(self):
        self.client.force_authenticate(None)
        self.assertEqual(self.client.post(f'/api/sessions/{self.session.pk}/review/', {'rating': 5}).status_code, 401)

    def test_contact_data_in_the_comment_is_masked(self):
        self.review(self.learner, 5, 'Escríbeme a pepe@gmail.com o al 3001234567')
        comment = Review.objects.get().comment
        self.assertNotIn('pepe@gmail.com', comment)
        self.assertNotIn('3001234567', comment)

    def test_comment_too_long_is_rejected(self):
        self.assertEqual(self.review(self.learner, 5, 'x' * 501).status_code, 400)

    def test_each_learner_of_a_group_class_can_review(self):
        post = testing.offer(self.tutor, days=6, hour=9, capacity=2)
        from tutoring import services
        services.respond(self.learner, post.pk, '')
        services.respond(self.other, post.pk, '')
        session = post.sessions.get()
        testing.move_to_past(session)
        lifecycle.complete_due_sessions()
        self.assertEqual(self.review(self.learner, 5, session=session).status_code, 201)
        self.assertEqual(self.review(self.other, 3, session=session).status_code, 201)


class AbsentLearnerTests(Base):
    """HU-21: quien quedó registrado como ausente no califica esa tutoría (evita reseñas de una clase que no vio)."""

    def test_learner_marked_absent_cannot_review(self):
        AttendanceReport.objects.create(session=self.session, reporter=self.tutor, attendee=self.learner, attended=False)
        r = self.review(self.learner, 1, 'No me gustó')
        self.assertEqual((r.status_code, r.data['code']), (409, 'ABSENT'))
        self.assertFalse(Review.objects.exists())

    def test_learner_marked_present_can_review(self):
        AttendanceReport.objects.create(session=self.session, reporter=self.tutor, attendee=self.learner, attended=True)
        self.assertEqual(self.review(self.learner, 5).status_code, 201)

    def test_learner_who_says_the_tutor_did_not_come_can_still_review(self):
        AttendanceReport.objects.create(session=self.session, reporter=self.learner, attendee=self.tutor, attended=False)
        self.assertEqual(self.review(self.learner, 1, 'La tutora no llegó').status_code, 201)


class AverageTests(Base):
    def test_average_is_real_and_visible_in_every_tutor_view(self):
        self.review(self.learner, 5)
        second = completed_session(self.tutor, self.other, days=4, hour=15)
        self.review(self.other, 4, session=second)
        card = self.tutor_card()
        self.assertEqual((card['rating_avg'], card['rating_count']), (4.5, 2))
        self.client.force_authenticate(None)
        found = next(t for t in self.client.get('/api/tutors/').data if t['id'] == str(self.tutor.pk))
        self.assertEqual((found['rating_avg'], found['rating_count']), (4.5, 2))
        self.client.force_authenticate(self.tutor)
        me = self.client.get('/api/accounts/me/').data
        self.assertEqual((me['rating_avg'], me['rating_count']), (4.5, 2))

    def test_without_reviews_the_average_is_null_not_zero(self):
        card = self.tutor_card()
        self.assertEqual((card['rating_avg'], card['rating_count']), (None, 0))

    def test_public_list_hides_full_names_and_contact_data(self):
        self.review(self.learner, 5, 'Excelente')
        data = self.client.get(f'/api/tutors/{self.tutor.pk}/reviews/').data
        self.assertEqual((data['average'], data['count']), (5.0, 1))
        row = data['results'][0]
        self.assertEqual(row['reviewer_name'], 'Aprendiz U.')
        self.assertNotIn('reviewer', row)
        self.assertNotIn('aprendiz@unal.edu.co', str(data))

    def test_public_list_of_a_non_tutor_is_rejected(self):
        self.assertEqual(self.client.get(f'/api/tutors/{self.other.pk}/reviews/').status_code, 400)

    def test_session_list_shows_my_review(self):
        self.review(self.learner, 3, 'Regular')
        self.client.force_authenticate(self.learner)
        mine = next(s for s in self.client.get('/api/sessions/mine/').data if s['id'] == str(self.session.pk))
        self.assertEqual((mine['my_review']['rating'], mine['my_review']['comment']), (3, 'Regular'))
        self.client.force_authenticate(self.tutor)
        theirs = next(s for s in self.client.get('/api/sessions/mine/').data if s['id'] == str(self.session.pk))
        self.assertIsNone(theirs['my_review'])

    def test_tutor_list_queries_do_not_grow_with_reviews(self):
        def queries():
            cache.clear()
            with CaptureQueriesContext(connection) as ctx:
                self.client.get('/api/tutors/')
            return len(ctx.captured_queries)
        self.review(self.learner, 5)
        before = queries()
        for i in range(4):
            extra = testing.account(f'extra{i}@unal.edu.co', f'Extra {i}')
            review_session = completed_session(self.tutor, extra, days=7 + i, hour=8)
            self.review(extra, 4, session=review_session)
        self.client.force_authenticate(None)
        self.assertEqual(queries(), before)


class ModerationTests(Base):
    def setUp(self):
        super().setUp()
        self.review(self.learner, 1, 'Mala')
        self.item = Review.objects.get()

    def hide(self, user=None, reason='Lenguaje ofensivo'):
        self.client.force_authenticate(user or self.admin)
        return self.client.post(f'/api/admin/reviews/{self.item.pk}/hide/', {'reason': reason}, format='json')

    def test_hidden_review_leaves_average_and_public_list(self):
        self.assertEqual(self.tutor_card()['rating_avg'], 1.0)
        r = self.hide()
        self.assertEqual((r.status_code, r.data['status'], r.data['moderation_reason']), (200, 'HIDDEN', 'Lenguaje ofensivo'))
        card = self.tutor_card()
        self.assertEqual((card['rating_avg'], card['rating_count']), (None, 0))
        self.assertEqual(self.client.get(f'/api/tutors/{self.tutor.pk}/reviews/').data['count'], 0)

    def test_restore_brings_it_back(self):
        self.hide()
        self.client.force_authenticate(self.admin)
        r = self.client.post(f'/api/admin/reviews/{self.item.pk}/restore/')
        self.assertEqual((r.status_code, r.data['status'], r.data['moderation_reason']), (200, 'VISIBLE', ''))
        self.assertEqual(self.tutor_card()['rating_avg'], 1.0)

    def test_reason_is_required_to_hide(self):
        self.assertEqual(self.hide(reason='  ').status_code, 400)
        self.item.refresh_from_db()
        self.assertEqual(self.item.status, Review.Status.VISIBLE)

    def test_only_admins_moderate(self):
        for user in (self.learner, self.tutor):
            self.assertEqual(self.hide(user).status_code, 403)
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get('/api/admin/reviews/').status_code, 401)
        self.client.force_authenticate(self.learner)
        self.assertEqual(self.client.get('/api/admin/reviews/').status_code, 403)

    def test_actions_are_audited(self):
        self.hide()
        self.client.post(f'/api/admin/reviews/{self.item.pk}/restore/')
        actions = list(AdminAuditLog.objects.order_by('id').values_list('action', flat=True))
        self.assertEqual(actions, ['REVIEW_HIDDEN', 'REVIEW_RESTORED'])

    def test_admin_list_filters_by_status_and_shows_everything_needed(self):
        self.client.force_authenticate(self.admin)
        rows = self.client.get('/api/admin/reviews/').data
        self.assertEqual((len(rows), rows[0]['reviewer'], rows[0]['tutor']), (1, 'Aprendiz Uno Pérez', 'Tutora Uno'))
        self.assertEqual(self.client.get('/api/admin/reviews/?status=HIDDEN').data, [])
        self.assertEqual(self.client.get('/api/admin/reviews/?status=NOPE').status_code, 400)

    def test_author_still_sees_their_hidden_review_as_hidden(self):
        self.hide()
        self.client.force_authenticate(self.learner)
        mine = next(s for s in self.client.get('/api/sessions/mine/').data if s['id'] == str(self.session.pk))
        self.assertEqual(mine['my_review']['status'], 'HIDDEN')

    def test_cannot_review_again_after_being_hidden(self):
        self.hide()
        self.assertEqual(self.review(self.learner, 5).status_code, 409)
