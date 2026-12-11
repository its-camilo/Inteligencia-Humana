"""Métricas de administración: usuarios, tutorías por materia y cancelaciones.

Corre con: python manage.py test tutoring
"""
from datetime import timedelta

from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APITestCase

from accounts import services as account_services
from accounts.models import TutorProfile
from config import testing
from payments.models import Payment
from tutoring import services, synthetic
from tutoring.models import Post


class MetricsTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.admin, _ = account_services.create_local_admin('admin', 'una-clave-larga-y-unica-1')
        self.calc = testing.subject('Cálculo diferencial')
        self.guitar = testing.subject('Guitarra', 'Artístico')
        self.tutor = testing.tutor('tutor@unal.edu.co', [self.calc, self.guitar])
        self.l1, self.l2, self.l3 = (testing.account(f'l{i}@unal.edu.co') for i in (1, 2, 3))
        self.client.force_authenticate(self.admin)

    def metrics(self, **params):
        return self.client.get('/api/admin/metrics/', params).data

    def session(self, learner, subject, days, hour=10):
        post = testing.offer(self.tutor, subj=subject, days=days, hour=hour)
        services.respond(learner, post.pk, '')
        return post.sessions.get()

    def test_empty_platform_has_zero_rates_not_errors(self):
        data = self.metrics()
        self.assertEqual(data['sessions']['total'], 0)
        self.assertEqual(data['sessions']['cancellation_rate'], 0.0)
        self.assertEqual(data['sessions']['by_subject'], [])

    def test_users_are_counted_without_admins_and_with_tutor_status(self):
        testing.tutor('pendiente@unal.edu.co', approved=False)
        rejected = testing.tutor('rechazado@unal.edu.co')
        TutorProfile.objects.filter(account=rejected).update(approval_status='REJECTED')
        users = self.metrics()['users']
        self.assertEqual(users['total'], 6)  # tutor, 3 aprendices, pendiente, rechazado; sin el administrador local
        self.assertEqual((users['tutors_approved'], users['tutors_pending'], users['tutors_rejected']), (1, 1, 1))
        self.assertIsNone(users['new_in_period'])

    def test_sessions_by_subject_with_completed_and_cancelled(self):
        done = self.session(self.l1, self.calc, 3)
        testing.move_to_past(done)
        s2 = self.session(self.l2, self.calc, 4)
        services.cancel_session(self.l2, s2.pk)
        self.session(self.l3, self.guitar, 5)
        data = self.metrics()
        self.assertEqual({k: data['sessions'][k] for k in ('total', 'scheduled', 'completed', 'cancelled')},
                         {'total': 3, 'scheduled': 1, 'completed': 1, 'cancelled': 1})
        by = {r['subject']: r for r in data['sessions']['by_subject']}
        self.assertEqual((by['Cálculo diferencial']['total'], by['Cálculo diferencial']['completed'],
                          by['Cálculo diferencial']['cancelled']), (2, 1, 1))
        self.assertEqual(by['Cálculo diferencial']['cancellation_rate'], 0.5)
        self.assertEqual(by['Guitarra']['category'], 'Artístico')
        self.assertEqual(data['sessions']['by_subject'][0]['subject'], 'Cálculo diferencial')  # la más pedida primero

    def test_cancellations_block(self):
        s = self.session(self.l1, self.calc, 3)
        self.session(self.l2, self.guitar, 4)
        services.cancel_session(self.l1, s.pk)
        withdrawn = testing.offer(self.tutor, days=6)
        services.cancel_post(self.tutor, withdrawn.pk)
        c = self.metrics()['cancellations']
        self.assertEqual((c['sessions_cancelled'], c['rate']), (1, 0.5))
        self.assertEqual(c['posts_withdrawn'], 1)  # cancelar una tutoría no retira su publicación; retirar sí
        self.assertEqual([r['subject'] for r in c['by_subject']], ['Cálculo diferencial'])

    def test_finished_sessions_are_closed_before_counting(self):
        testing.move_to_past(self.session(self.l1, self.calc, 3))
        self.assertEqual(self.metrics()['sessions']['completed'], 1)

    def test_demo_data_is_excluded_unless_requested(self):
        before = self.metrics()
        synthetic.enable()
        after = self.metrics()
        self.assertEqual(after['users']['total'], before['users']['total'])
        self.assertEqual(after['sessions']['total'], before['sessions']['total'])
        with_demo = self.metrics(include_demo=1)
        self.assertGreater(with_demo['users']['total'], before['users']['total'])
        self.assertGreater(with_demo['sessions']['total'], 0)
        self.assertTrue(with_demo['include_demo'])

    def test_date_range_filters_sessions_and_new_users(self):
        self.session(self.l1, self.calc, 3)
        self.session(self.l2, self.calc, 20)
        today = timezone.localdate()
        data = self.metrics(**{'from': (today + timedelta(days=15)).isoformat(), 'to': (today + timedelta(days=25)).isoformat()})
        self.assertEqual(data['sessions']['total'], 1)
        self.assertEqual(data['period']['from'], (today + timedelta(days=15)).isoformat())
        self.assertEqual(data['users']['new_in_period'], 0)
        everything = self.metrics(**{'from': (today - timedelta(days=1)).isoformat()})
        self.assertEqual(everything['sessions']['total'], 2)
        self.assertEqual(everything['users']['new_in_period'], 4)  # la tutora y los tres aprendices

    def test_bad_dates_are_refused(self):
        self.assertEqual(self.client.get('/api/admin/metrics/', {'from': 'ayer'}).status_code, 400)
        r = self.client.get('/api/admin/metrics/', {'from': '2026-12-10', 'to': '2026-12-01'})
        self.assertEqual((r.status_code, r.data['code']), (400, 'INVALID'))

    def test_regular_users_cannot_read_metrics(self):
        self.client.force_authenticate(self.l1)
        self.assertEqual(self.client.get('/api/admin/metrics/').status_code, 403)

    def test_posts_withdrawn_counts_only_cancelled_status(self):
        Post.objects.all().delete()
        testing.offer(self.tutor, days=3)
        self.assertEqual(self.metrics()['cancellations']['posts_withdrawn'], 0)


class MetricsDashboardTests(APITestCase):
    """Punto 7: filtros de materia, tutor y estado; cobros; serie diaria y opciones de filtro."""

    def setUp(self):
        cache.clear()
        self.admin, _ = account_services.create_local_admin('admin', 'una-clave-larga-y-unica-1')
        self.calc = testing.subject('Cálculo diferencial')
        self.guitar = testing.subject('Guitarra', 'Artístico')
        self.ana = testing.tutor('ana@unal.edu.co', [self.calc], name='Ana Tutora')
        self.beto = testing.tutor('beto@unal.edu.co', [self.guitar], name='Beto Tutor')
        self.l1, self.l2 = testing.account('m1@unal.edu.co'), testing.account('m2@unal.edu.co')
        self.paid = self.session_in(self.calc, self.ana, self.l1, days=3, price=25000)
        self.cancelled = self.session_in(self.calc, self.ana, self.l2, days=4, price=0)  # gratis: sin cobro
        services.cancel_session(self.l2, self.cancelled.pk)
        self.guitar_session = self.session_in(self.guitar, self.beto, self.l1, days=5, price=12000)
        self.client.force_authenticate(self.admin)

    def session_in(self, subject, tutor, learner, days, price):
        """Tutoría en una materia concreta. Con precio, el cobro queda aprobado (como tras pagar)."""
        post = testing.offer(tutor, subj=subject, days=days, price=price)
        services.respond(learner, post.pk, '', charge=False)
        session = post.sessions.get()
        if price:
            Payment.objects.create(session=session, payer=learner, reference=f'M-{post.pk}-{days}',
                                   amount_in_cents=price * 100, status=Payment.Status.APPROVED,
                                   refund_status=Payment.Refund.NONE, paid_at=timezone.now())
        return session

    def metrics(self, **params):
        return self.client.get('/api/admin/metrics/', params).data

    def test_subject_filter_limits_sessions_and_money(self):
        data = self.metrics(subject_id=self.guitar.pk)
        self.assertEqual(data['sessions']['total'], 1)
        self.assertEqual(data['revenue']['collected'], 12000)
        self.assertEqual(data['filters']['subject_id'], str(self.guitar.pk))

    def test_tutor_filter_uses_the_tutor_who_teaches(self):
        data = self.metrics(tutor_id=self.ana.pk)
        self.assertEqual(data['sessions']['total'], 2)
        self.assertEqual(data['revenue']['collected'], 25000)  # la cancelada no cuenta como cobro vigente
        self.assertEqual([r['tutor'] for r in data['sessions']['by_tutor']], ['Ana Tutora'])

    def test_status_filter(self):
        data = self.metrics(status='CANCELLED')
        self.assertEqual((data['sessions']['total'], data['sessions']['cancelled']), (1, 1))
        self.assertEqual(data['filters']['status'], 'CANCELLED')

    def test_bad_filters_are_refused(self):
        self.assertEqual(self.client.get('/api/admin/metrics/', {'status': 'NOPE'}).status_code, 400)
        self.assertEqual(self.client.get('/api/admin/metrics/', {'tutor_id': 'abc'}).status_code, 400)

    def test_revenue_block_counts_paid_and_pending_refunds(self):
        pay = Payment.objects.get(session=self.paid)
        Payment.objects.create(session=self.guitar_session, payer=self.l2, reference='REF-RF-1',
                               amount_in_cents=12000 * 100, status=Payment.Status.APPROVED,
                               refund_status=Payment.Refund.PENDING, paid_at=timezone.now())
        data = self.metrics()
        self.assertEqual(data['revenue']['collected'], 25000 + 12000)  # pagos vigentes
        self.assertEqual(data['revenue']['paid_seats'], 2)
        self.assertEqual(data['revenue']['average_ticket'], round((25000 + 12000) / 2))
        self.assertEqual(data['revenue']['refund_pending'], 12000)
        self.assertEqual(pay.refund_status, Payment.Refund.NONE)

    def test_daily_series_has_one_row_per_day_of_tutorials(self):
        data = self.metrics()
        days = [row['date'] for row in data['daily']]
        self.assertEqual(days, sorted(days))
        self.assertEqual(sum(row['total'] for row in data['daily']), data['sessions']['total'])
        self.assertEqual(sum(row['cancelled'] for row in data['daily']), 1)

    def test_filter_options_list_subjects_and_tutors_of_the_period(self):
        options = self.metrics()['options']
        self.assertEqual(sorted(s['name'] for s in options['subjects']), ['Cálculo diferencial', 'Guitarra'])
        self.assertEqual(sorted(t['name'] for t in options['tutors']), ['Ana Tutora', 'Beto Tutor'])
        self.assertEqual({s['id'] for s in options['statuses']}, {'SCHEDULED', 'COMPLETED', 'CANCELLED'})

    def test_tutor_ranking_shows_cancellation_rate(self):
        row = next(r for r in self.metrics()['sessions']['by_tutor'] if r['tutor'] == 'Ana Tutora')
        self.assertEqual((row['total'], row['cancelled'], row['cancellation_rate']), (2, 1, 0.5))
