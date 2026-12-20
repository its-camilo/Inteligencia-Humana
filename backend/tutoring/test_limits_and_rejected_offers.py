"""Puntos 1 y 4 del lote: límites de precio y cupo al publicar, y ofertas de tutores rechazados fuera de cartelera.

Correr con: DB_ENGINE=sqlite python manage.py test tutoring.test_limits_and_rejected_offers
"""
from django.core.cache import cache
from rest_framework.test import APITestCase

from accounts.admin_views import review_tutor
from accounts.models import TutorProfile
from config import testing
from config.errors import DomainError
from tutoring import services
from tutoring.limits import check_publish_limits, validate_publish_price
from tutoring.models import Post


def future_slot(days=3, hour=10):
    start = testing.in_days(days, hour)
    return start, start.replace(hour=hour + 1)


class PublishLimitsApiTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.subject = testing.subject()
        self.tutor = testing.tutor('limites@unal.edu.co', [self.subject])
        self.client.force_authenticate(self.tutor)

    def body(self, **over):
        start, end = future_slot()
        return {'type': 'OFFER', 'subject_id': str(self.subject.pk), 'title': 'Clase de prueba',
                'description': '', 'modality': 'VIRTUAL', 'place': '', 'price': 20000, 'capacity': 4,
                'starts_at': start.isoformat(), 'ends_at': end.isoformat(), **over}

    def publish(self, **over):
        return self.client.post('/api/posts/', self.body(**over), format='json')

    def test_price_bounds_are_inclusive_15000_and_500000(self):
        self.assertEqual(self.publish(price=15000).status_code, 201)
        self.assertEqual(self.publish(price=500000).status_code, 201)

    def test_paid_price_of_14999_is_refused_with_a_clear_message(self):
        r = self.publish(price=14999)
        self.assertEqual(r.status_code, 400)
        self.assertIn('$15.000', r.data['detail'])
        self.assertEqual(Post.objects.filter(author=self.tutor).count(), 0)
        r2 = self.publish(price=1500)
        self.assertEqual(r2.status_code, 400)
        self.assertIn('gratuita', r2.data['detail'].lower())

    def test_free_class_can_be_published(self):
        self.assertEqual(self.publish(price=0).status_code, 201)

    def test_price_above_maximum_is_refused(self):
        r = self.publish(price=500001)
        self.assertEqual(r.status_code, 400)
        self.assertIn('$500.000', r.data['detail'])

    def test_capacity_bounds_for_offers_are_1_to_40(self):
        self.assertEqual(self.publish(capacity=1).status_code, 201)
        self.assertEqual(self.publish(capacity=40).status_code, 201)
        self.assertEqual(self.publish(capacity=0).status_code, 400)
        r = self.publish(capacity=41)
        self.assertEqual(r.status_code, 400)
        self.assertIn('40', r.data['detail'])

    def test_direct_request_price_is_validated_too(self):
        tutor = testing.tutor('pidele@unal.edu.co', [self.subject], slots=[future_slot()])
        learner = testing.account('pide@unal.edu.co')
        start, end = future_slot()
        body = {'subject_id': str(self.subject.pk), 'title': 'Pido ayuda', 'description': '', 'modality': 'VIRTUAL',
                'place': '', 'price': 1500, 'starts_at': start.isoformat(), 'ends_at': end.isoformat()}
        self.client.force_authenticate(learner)
        r = self.client.post(f'/api/tutors/{tutor.pk}/requests/', body, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('$15.000', r.data['detail'])

    def test_service_layer_limits_helper_refuses_out_of_range(self):
        validate_publish_price(0)
        check_publish_limits(0, 1)
        check_publish_limits(15000, 1)
        check_publish_limits(500000, 40)
        with self.assertRaises(DomainError) as ctx:
            check_publish_limits(14999, 1)
        self.assertEqual(ctx.exception.code, 'PRICE_RANGE')
        with self.assertRaises(DomainError) as ctx:
            check_publish_limits(15000, 41)
        self.assertEqual(ctx.exception.code, 'CAPACITY_RANGE')

    def test_free_offer_enrollment_needs_no_payment(self):
        from tutoring.models import TutoringSession
        learner = testing.account('toma-gratis@unal.edu.co')
        free = self.publish(price=0, capacity=2).data
        self.client.force_authenticate(learner)
        r = self.client.post(f'/api/posts/{free["id"]}/responses/', {'message': ''}, format='json')
        self.assertEqual(r.status_code, 201)
        self.assertTrue(TutoringSession.objects.filter(post_id=free['id'], status='SCHEDULED').exists())

    def test_existing_data_outside_the_range_is_still_readable(self):
        # Una oferta vieja, creada antes de los límites: precio gratis y 50 cupos.
        old = testing.offer(self.tutor, price=20000, capacity=2)
        Post.objects.filter(pk=old.pk).update(price=0, capacity=50)  # como quedaron antes de la validación
        self.client.force_authenticate(None)
        board = self.client.get('/api/posts/')
        self.assertEqual(board.status_code, 200)
        row = next(x for x in board.data if x['id'] == str(old.pk))
        self.assertEqual((row['price'], row['capacity']), (0, 50))
        self.assertEqual(self.client.get(f'/api/posts/{old.pk}/').status_code, 200)


class RejectedTutorOffersTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.admin = testing.account('admin@admin.local', is_admin=True, is_local_admin=True)
        self.subject = testing.subject('Cálculo diferencial')
        self.tutor = testing.tutor('rechazada@unal.edu.co', [self.subject], name='Tutora Rechazada')
        self.offer = testing.offer(self.tutor, subj=self.subject, price=20000, capacity=2)
        self.learner = testing.account('aprendiz@unal.edu.co', 'Aprendiz')

    def reject(self):
        review_tutor(self.admin, self.tutor.pk, False, 'Perfil incompleto, falta la presentación')

    def approve(self):
        review_tutor(self.admin, self.tutor.pk, True, '')

    def board_ids(self, **params):
        return {x['id'] for x in self.client.get('/api/posts/', params).data}

    def test_offer_is_on_the_board_while_the_tutor_is_approved(self):
        self.assertIn(str(self.offer.pk), self.board_ids())

    def test_rejected_tutor_offers_leave_board_and_search(self):
        self.reject()
        self.assertNotIn(str(self.offer.pk), self.board_ids())
        self.assertNotIn(str(self.offer.pk), self.board_ids(text='Clase de prueba'))
        self.assertNotIn(str(self.offer.pk), self.board_ids(subject_id=self.subject.pk))

    def test_rejected_tutor_offers_leave_favorites(self):
        from accounts.models import FavoriteTutor
        FavoriteTutor.objects.create(account=self.learner, tutor=self.tutor)
        self.client.force_authenticate(self.learner)
        self.assertIn(str(self.offer.pk), [x['id'] for x in self.client.get('/api/favorites/offers/').data])
        self.reject()
        self.assertEqual(self.client.get('/api/favorites/offers/').data, [])

    def test_others_cannot_open_or_join_a_rejected_offer(self):
        self.reject()
        self.assertEqual(self.client.get(f'/api/posts/{self.offer.pk}/').status_code, 404)
        self.client.force_authenticate(self.learner)
        self.assertEqual(self.client.get(f'/api/posts/{self.offer.pk}/').status_code, 404)
        r = self.client.post(f'/api/posts/{self.offer.pk}/responses/', {'message': ''}, format='json')
        self.assertEqual((r.status_code, r.data['code']), (400, 'CLOSED'))

    def test_the_author_still_sees_their_own_offer(self):
        self.reject()
        self.client.force_authenticate(self.tutor)
        self.assertEqual(self.client.get(f'/api/posts/{self.offer.pk}/').status_code, 200)
        mine = self.client.get('/api/posts/', {'author_id': self.tutor.pk}).data
        self.assertIn(str(self.offer.pk), [x['id'] for x in mine])

    def test_approving_again_brings_the_offers_back(self):
        self.reject()
        self.assertNotIn(str(self.offer.pk), self.board_ids())
        self.approve()
        self.assertIn(str(self.offer.pk), self.board_ids())
        self.assertEqual(self.client.get(f'/api/posts/{self.offer.pk}/').status_code, 200)

    def test_requests_from_a_rejected_person_are_not_hidden(self):
        request = testing.account('pide@unal.edu.co')
        start = testing.in_days(4)
        req = Post.objects.create(author=request, type=Post.Type.REQUEST, subject=self.subject, title='Pido ayuda',
                                  description='', modality='VIRTUAL', place='', price=0, capacity=1,
                                  starts_at=start, ends_at=start.replace(hour=start.hour + 1))
        self.reject()
        self.assertIn(str(req.pk), self.board_ids())

    def test_a_tutor_that_is_not_approved_cannot_be_answered_as_offer(self):
        self.reject()
        self.assertEqual(TutorProfile.objects.get(account=self.tutor).approval_status, 'REJECTED')
        with self.assertRaises(DomainError):
            services.respond(self.learner, self.offer.pk, '')
