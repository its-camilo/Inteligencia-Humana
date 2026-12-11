"""Pruebas de las reglas de negocio a través de la API (como las usaría el front).

Correr: python manage.py test
"""
from datetime import timedelta

from django.utils import timezone
from rest_framework.test import APITestCase

from accounts.availability import slot_for
from accounts.models import Account, TutorProfile
from catalog.models import Category, Subject

from .models import Post, TutoringSession


def make_account(user: str, tutor_of: list[Subject] | None = None) -> Account:
    email = f'{user}@unal.edu.co'
    a = Account.objects.create(username=email, email=email, full_name=user.title())
    if tutor_of is not None:
        tp = TutorProfile.objects.create(approval_status='APPROVED', account=a, active=True)
        tp.subjects.set(tutor_of)
    return a


class TutoringFlowTests(APITestCase):
    def setUp(self):
        self.subject = Subject.objects.create(category=Category.objects.create(name='Académico'), name='Cálculo')
        self.learner = make_account('ana')
        self.tutor = make_account('beto', tutor_of=[self.subject])
        self.tutor2 = make_account('caro', tutor_of=[self.subject])
        self.start = (timezone.now() + timedelta(days=2)).replace(microsecond=0)

    def as_user(self, account):
        self.client.force_authenticate(account)
        return self.client

    def publish(self, author, **extra):
        # La API ya no publica precio 0: se publica con el mínimo y el flujo gratis se fija después en la base.
        body = {'type': 'REQUEST', 'subject_id': self.subject.pk, 'title': 'Integrales por partes',
                'modality': 'VIRTUAL', 'price': 2000, 'capacity': 1,
                'starts_at': self.start.isoformat(), 'ends_at': (self.start + timedelta(hours=2)).isoformat(), **extra}
        r = self.as_user(author).post('/api/posts/', body, format='json')
        if r.status_code == 201:
            Post.objects.filter(pk=r.data['id']).update(price=0)  # prueba de flujo gratis (dato sin precio)
        return r

    def apply(self, tutor, post_id):
        return self.as_user(tutor).post(f'/api/posts/{post_id}/responses/',
                                        {'message': 'Fui monitor de este curso dos semestres.'}, format='json')

    def test_in_person_requires_place(self):  # BR-04
        r = self.publish(self.learner, modality='IN_PERSON', place='')
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.data['code'], 'INVALID')

    def test_only_tutors_can_apply(self):  # BR-06
        post_id = self.publish(self.learner).data['id']
        other = make_account('dani')
        self.assertEqual(self.apply(other, post_id).data['code'], 'NOT_TUTOR')

    def test_cannot_apply_to_own_post(self):  # BR-08
        post_id = self.publish(self.tutor).data['id']
        self.assertEqual(self.apply(self.tutor, post_id).data['code'], 'OWN_POST')

    def test_choosing_one_rejects_the_others(self):  # BR-09
        post_id = self.publish(self.learner).data['id']
        self.apply(self.tutor, post_id)
        self.apply(self.tutor2, post_id)
        responses = self.as_user(self.learner).get(f'/api/posts/{post_id}/responses/').data
        chosen = next(r for r in responses if r['responder_id'] == str(self.tutor.pk))
        r = self.as_user(self.learner).post(f'/api/responses/{chosen["id"]}/accept/')
        self.assertEqual(r.status_code, 204)
        statuses = {x['responder_id']: x['status'] for x in self.client.get(f'/api/posts/{post_id}/responses/').data}
        self.assertEqual(statuses, {str(self.tutor.pk): 'ACCEPTED', str(self.tutor2.pk): 'REJECTED'})
        self.assertEqual(Post.objects.get(pk=post_id).status, 'FULL')
        self.assertEqual(TutoringSession.objects.filter(post_id=post_id).count(), 1)

    def test_schedule_conflict_blocks_confirmation(self):  # BR-10
        first = self.publish(self.learner).data['id']
        second = self.publish(make_account('eva')).data['id']
        self.apply(self.tutor, first)
        self.apply(self.tutor, second)
        rid = self.as_user(self.learner).get(f'/api/posts/{first}/responses/').data[0]['id']
        self.as_user(self.learner).post(f'/api/responses/{rid}/accept/')
        eva = Account.objects.get(email='eva@unal.edu.co')
        rid2 = self.as_user(eva).get(f'/api/posts/{second}/responses/').data[0]['id']
        r = self.as_user(eva).post(f'/api/responses/{rid2}/accept/')
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.data['code'], 'SCHEDULE_CONFLICT')

    def test_offer_fills_up(self):
        post_id = self.publish(self.tutor, type='OFFER', capacity=1).data['id']
        r = self.as_user(self.learner).post(f'/api/posts/{post_id}/responses/', {'message': ''}, format='json')
        self.assertEqual(r.status_code, 201)
        self.assertEqual(Post.objects.get(pk=post_id).status, 'FULL')

    def test_offer_checks_tutor_schedule_before_enrolling(self):  # BR-10
        offer = self.publish(self.tutor, type='OFFER', capacity=2).data['id']
        request = self.publish(self.learner).data['id']  # mismo horario, otra publicación
        self.apply(self.tutor, request)
        rid = self.as_user(self.learner).get(f'/api/posts/{request}/responses/').data[0]['id']
        self.assertEqual(self.as_user(self.learner).post(f'/api/responses/{rid}/accept/').status_code, 204)

        eva = make_account('eva')
        r = self.as_user(eva).post(f'/api/posts/{offer}/responses/', {'message': ''}, format='json')
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.data['code'], 'SCHEDULE_CONFLICT')
        self.assertEqual(Post.objects.get(pk=offer).status, 'OPEN')

    def test_offer_enrolls_more_learners_when_tutor_is_free(self):  # BR-10 sin falsos positivos
        offer = self.publish(self.tutor, type='OFFER', capacity=3).data['id']
        for user in ('fer', 'gus', 'hugo'):
            r = self.as_user(make_account(user)).post(f'/api/posts/{offer}/responses/', {'message': ''}, format='json')
            self.assertEqual(r.status_code, 201)
        self.assertEqual(Post.objects.get(pk=offer).status, 'FULL')
        self.assertEqual(TutoringSession.objects.get(post_id=offer).participants.filter(account=self.tutor).count(), 1)

    def test_direct_request_accept_and_reject(self):  # HU-08, HU-10
        slot_for(self.tutor.tutor_profile, self.start - timedelta(hours=1), self.start + timedelta(hours=4)).save()
        body = {'subject_id': self.subject.pk, 'title': 'Repaso de derivadas', 'modality': 'VIRTUAL',
                'price': 2000, 'starts_at': self.start.isoformat(),
                'ends_at': (self.start + timedelta(hours=1)).isoformat()}
        r = self.as_user(self.learner).post(f'/api/tutors/{self.tutor.pk}/requests/', body, format='json')
        self.assertEqual(r.status_code, 201)
        post_id = r.data['id']
        Post.objects.filter(pk=post_id).update(price=0)  # el flujo de esta prueba es gratis
        self.assertEqual(self.client.get('/api/posts/').data, [])  # no aparece en la cartelera

        incoming = self.as_user(self.tutor).get('/api/requests/incoming/').data
        self.assertEqual([p['id'] for p in incoming], [post_id])
        self.as_user(self.tutor).post(f'/api/posts/{post_id}/answer/', {'accept': True}, format='json')
        sessions = self.as_user(self.learner).get('/api/sessions/mine/').data
        self.assertEqual(sessions[0]['my_role'], 'LEARNER')
        self.assertEqual(sessions[0]['counterparts'][0]['institutional_email'], 'beto@unal.edu.co')

        outside = {**body, 'starts_at': (self.start + timedelta(hours=5)).isoformat(),
                   'ends_at': (self.start + timedelta(hours=6)).isoformat()}
        r = self.as_user(self.learner).post(f'/api/tutors/{self.tutor.pk}/requests/', outside, format='json')
        self.assertEqual(r.data['code'], 'OUT_OF_AVAILABILITY')


class SignUpTests(APITestCase):
    def test_email_sign_in_then_register(self):  # HU-01
        r = self.client.post('/api/auth/email/', {'email': 'Nuevo@unal.edu.co'}, format='json')
        self.assertTrue(r.data['sign_up_required'])
        body = {'sign_up_token': r.data['sign_up_token'], 'full_name': 'Nuevo Estudiante', 'consent': True}
        r = self.client.post('/api/accounts/register/', body, format='json')
        self.assertEqual(r.status_code, 201)
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {r.data["access"]}')
        me = self.client.get('/api/accounts/me/').data
        self.assertEqual(me['institutional_email'], 'nuevo@unal.edu.co')
        # Segundo ingreso: ya entrega tokens.
        self.assertIn('access', self.client.post('/api/auth/email/', {'email': 'nuevo@unal.edu.co'}, format='json').data)

    def test_rejects_other_domains(self):
        r = self.client.post('/api/auth/email/', {'email': 'alguien@gmail.com'}, format='json')
        self.assertEqual(r.data['code'], 'EMAIL_DOMAIN')

    def test_register_requires_consent(self):  # Ley 1581
        token = self.client.post('/api/auth/email/', {'email': 'x@unal.edu.co'}, format='json').data['sign_up_token']
        r = self.client.post('/api/accounts/register/',
                             {'sign_up_token': token, 'full_name': 'Equis', 'consent': False}, format='json')
        self.assertEqual(r.data['code'], 'CONSENT')
