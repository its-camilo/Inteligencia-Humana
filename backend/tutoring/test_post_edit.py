"""Issue #93, punto 6: editar una publicación con reglas de bloqueo.

Reglas (tutoring/services.py, EDIT_*):
- Título, descripción, lugar y materia: siempre, mientras la publicación esté abierta o agendada.
- Precio, fecha y hora, cupo: solo si no hay inscritos ni pagos. Con inscritos, el servidor responde 409
  con el nombre de los campos bloqueados y qué hacer.
- Tipo y modalidad: no se cambian.
- Con menos de 15 minutos para el inicio, o ya iniciada, no se edita.

Corre con: DB_ENGINE=sqlite python manage.py test tutoring.test_post_edit
"""
from datetime import timedelta

from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APITestCase

from config import testing
from payments.models import Payment
from tutoring import services
from tutoring.models import Post, TutoringSession


class PostEditBase(APITestCase):
    def setUp(self):
        cache.clear()
        self.tutor = testing.tutor('tutora.edita@unal.edu.co', name='Tutora Edita')
        self.learner = testing.account('aprendiz.edita@unal.edu.co', 'Aprendiz Edita')
        self.other = testing.account('otra.edita@unal.edu.co', 'Otra Persona')
        self.subject = testing.subject('Física mecánica')
        self.offer = testing.offer(self.tutor, subj=testing.subject('Cálculo diferencial'), days=3, hour=10,
                                   capacity=3, price=20000, modality='IN_PERSON', place='Edificio 404, salón 101')

    def patch(self, post, data, user=None):
        self.client.force_authenticate(user or self.tutor)
        return self.client.patch(f'/api/posts/{post.pk}/', data, format='json')

    def enroll(self, post=None, learner=None):
        """Un aprendiz toma cupo gratis: queda inscrito y agendado."""
        services.respond(learner or self.learner, (post or self.offer).pk, '', charge=False)

    def fresh(self, post=None):
        return Post.objects.get(pk=(post or self.offer).pk)


class PermissionTests(PostEditBase):
    def test_only_the_author_can_edit(self):
        self.assertEqual(self.patch(self.offer, {'title': 'Cambio'}, user=self.other).status_code, 403)
        self.assertEqual(self.fresh().title, 'Clase de prueba')

    def test_anonymous_gets_401(self):
        self.assertEqual(self.client.patch(f'/api/posts/{self.offer.pk}/', {'title': 'x'}, format='json').status_code, 401)

    def test_type_and_modality_cannot_change(self):
        r = self.patch(self.offer, {'modality': 'VIRTUAL'})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.fresh().modality, Post.Modality.IN_PERSON)
        self.assertEqual(self.patch(self.offer, {'type': 'REQUEST'}).status_code, 400)

    def test_closed_posts_cannot_be_edited(self):
        Post.objects.filter(pk=self.offer.pk).update(status=Post.Status.CANCELLED)
        r = self.patch(self.offer, {'title': 'Tarde'})
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.data['code'], 'STATE')

    def test_a_class_that_starts_within_15_minutes_cannot_be_edited(self):
        Post.objects.filter(pk=self.offer.pk).update(starts_at=timezone.now() + timedelta(minutes=10),
                                                     ends_at=timezone.now() + timedelta(minutes=70))
        r = self.patch(self.offer, {'title': 'Muy tarde'})
        self.assertEqual(r.data['code'], 'EDIT_CLOSED')

    def test_a_class_that_already_started_cannot_be_edited(self):
        Post.objects.filter(pk=self.offer.pk).update(starts_at=timezone.now() - timedelta(minutes=5),
                                                     ends_at=timezone.now() + timedelta(minutes=55))
        self.assertEqual(self.patch(self.offer, {'title': 'Ya empezó'}).data['code'], 'STATE')


class FieldsWithoutEnrollmentsTests(PostEditBase):
    def test_all_fields_change_when_nobody_is_enrolled_or_paid(self):
        new_start = testing.in_days(5, 15)
        r = self.patch(self.offer, {'title': 'Cálculo II', 'description': 'Series de Fourier', 'price': 35000,
                                    'capacity': 5, 'starts_at': new_start.isoformat(),
                                    'ends_at': (new_start + timedelta(hours=2)).isoformat(),
                                    'subject_id': str(self.subject.pk), 'place': 'Edificio 310'})
        self.assertEqual(r.status_code, 200, r.data)
        post = self.fresh()
        self.assertEqual((post.title, post.description, post.price, post.capacity), ('Cálculo II', 'Series de Fourier', 35000, 5))
        self.assertEqual(post.starts_at, new_start)
        self.assertEqual(post.subject, self.subject)
        self.assertEqual(post.place, 'Edificio 310')
        self.assertEqual(r.data['title'], 'Cálculo II')

    def test_price_must_follow_the_publish_rules(self):
        r = self.patch(self.offer, {'price': 1500})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.fresh().price, 20000)

    def test_capacity_must_follow_the_offer_rules(self):
        self.assertEqual(self.patch(self.offer, {'capacity': 0}).status_code, 400)
        self.assertEqual(self.patch(self.offer, {'capacity': 41}).status_code, 400)
        self.assertEqual(self.fresh().capacity, 3)

    def test_a_new_time_must_be_in_the_future_and_end_after_it_starts(self):
        start = testing.in_days(4, 9)
        self.assertEqual(self.patch(self.offer, {'starts_at': start.isoformat(),
                                                 'ends_at': start.isoformat()}).status_code, 400)

    def test_an_in_person_class_needs_a_place(self):
        self.assertEqual(self.patch(self.offer, {'place': '   '}).status_code, 400)

    def test_a_virtual_class_has_no_place(self):
        virtual = testing.offer(self.tutor, subj=self.subject, days=6, hour=9, price=0, place='')
        self.patch(virtual, {'place': 'Calle 45'})
        self.assertEqual(self.fresh(virtual).place, '')


class LockedFieldsTests(PostEditBase):
    def assert_locked(self, r, *fields):
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.data['code'], 'LOCKED')
        for field in fields:
            self.assertIn(field, r.data['detail'])
        self.assertIn('retírala y publícala de nuevo', r.data['detail'])

    def test_with_an_enrolled_learner_price_time_and_capacity_are_locked(self):
        self.enroll()
        r = self.patch(self.offer, {'price': 30000, 'capacity': 2})
        self.assert_locked(r, 'el precio', 'el cupo')
        self.assertEqual(self.fresh().price, 20000)
        self.assertEqual(self.fresh().capacity, 3)

    def test_changing_the_time_is_locked_with_an_enrolled_learner(self):
        self.enroll()
        start = testing.in_days(4, 12)
        r = self.patch(self.offer, {'starts_at': start.isoformat(), 'ends_at': (start + timedelta(hours=1)).isoformat()})
        self.assert_locked(r, 'la fecha y hora de inicio', 'la hora de fin')

    def test_the_safe_fields_still_change_with_an_enrolled_learner(self):
        self.enroll()
        r = self.patch(self.offer, {'title': 'Nuevo título', 'description': 'Más detalle', 'place': 'Salón 2',
                                    'subject_id': str(self.subject.pk)})
        self.assertEqual(r.status_code, 200)
        post = self.fresh()
        self.assertEqual((post.title, post.description, post.place, post.subject), ('Nuevo título', 'Más detalle', 'Salón 2', self.subject))

    def test_sending_the_same_locked_values_is_not_a_change(self):
        self.enroll()
        r = self.patch(self.offer, {'price': 20000, 'capacity': 3, 'title': 'Solo título'})
        self.assertEqual(r.status_code, 200)

    def test_a_pending_or_approved_payment_locks_the_same_way_as_an_enrollment(self):
        Payment.objects.create(post=self.offer, payer=self.learner, reference='IHT-EDIT-1', amount_in_cents=2000000,
                               status=Payment.Status.PENDING)
        self.assert_locked(self.patch(self.offer, {'price': 25000}), 'el precio')
        self.assertEqual(self.patch(self.offer, {'title': 'Con pago en curso'}).status_code, 200)

    def test_a_declined_or_withdrawn_response_does_not_lock_anything(self):
        services.respond(self.learner, self.offer.pk, '', charge=False)
        from tutoring.models import PostResponse
        PostResponse.objects.filter(post=self.offer).update(status=PostResponse.Status.WITHDRAWN)
        TutoringSession.objects.filter(post=self.offer).delete()
        self.assertEqual(self.patch(self.offer, {'price': 25000}).status_code, 200)

    def test_a_free_offer_locks_the_same_way_with_an_enrolled_learner(self):
        free = testing.offer(self.tutor, subj=self.subject, days=7, hour=8, price=0, capacity=2)
        self.enroll(free, learner=self.other)
        self.assert_locked(self.patch(free, {'capacity': 4}), 'el cupo')


class RequestEditTests(PostEditBase):
    def test_a_request_keeps_one_person_and_its_price_can_change_while_unpaid(self):
        start = testing.in_days(3, 16)
        request = Post.objects.create(
            author=self.learner, type=Post.Type.REQUEST, subject=self.subject, title='Pido ayuda', description='',
            modality=Post.Modality.VIRTUAL, place='', price=20000, capacity=1, starts_at=start,
            ends_at=start + timedelta(hours=1))
        self.assertEqual(self.patch(request, {'capacity': 4}, user=self.learner).status_code, 200)  # se ignora
        self.assertEqual(self.fresh(request).capacity, 1)
        self.assertEqual(self.patch(request, {'price': 25000}, user=self.learner).status_code, 200)
        self.assertEqual(self.fresh(request).price, 25000)


class DetailFlagTests(PostEditBase):
    def test_the_author_sees_whether_there_are_enrollments_and_others_do_not_see_it(self):
        self.client.force_authenticate(self.tutor)
        self.assertFalse(self.client.get(f'/api/posts/{self.offer.pk}/').data['has_enrollments'])
        self.enroll()
        self.assertTrue(self.client.get(f'/api/posts/{self.offer.pk}/').data['has_enrollments'])
        self.client.force_authenticate(self.other)
        self.assertNotIn('has_enrollments', self.client.get(f'/api/posts/{self.offer.pk}/').data)


class LegacyPriceEditTests(PostEditBase):
    """Publicaciones de $2.000, creadas antes del mínimo de $15.000: siguen editables sin tocar el precio."""

    def setUp(self):
        super().setUp()
        Post.objects.filter(pk=self.offer.pk).update(price=2000)

    def test_editing_only_the_title_keeps_the_old_price_and_succeeds(self):
        r = self.patch(self.offer, {'title': 'Título nuevo'})
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual((self.fresh().title, self.fresh().price), ('Título nuevo', 2000))

    def test_sending_the_same_old_price_does_not_trigger_the_new_minimum(self):
        r = self.patch(self.offer, {'title': 'Igual precio', 'price': 2000})
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(self.fresh().price, 2000)

    def test_changing_only_the_capacity_does_not_revalidate_the_old_price(self):
        r = self.patch(self.offer, {'capacity': 4})
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual((self.fresh().price, self.fresh().capacity), (2000, 4))

    def test_raising_the_price_to_a_paid_value_below_the_minimum_is_refused(self):
        r = self.patch(self.offer, {'price': 14999})
        self.assertEqual(r.status_code, 400)
        self.assertIn('$15.000', r.data['detail'])
        self.assertEqual(self.fresh().price, 2000)

    def test_changing_the_price_to_the_minimum_or_free_is_allowed(self):
        self.assertEqual(self.patch(self.offer, {'price': 15000}).status_code, 200)
        self.assertEqual(self.patch(self.offer, {'price': 0}).status_code, 200)
        self.assertEqual(self.fresh().price, 0)
