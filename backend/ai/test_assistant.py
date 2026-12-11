"""Asistente con acciones: propuestas, confirmación idempotente, cancelación, historial y seguridad.

Ninguna prueba toca la red: Wompi y el modelo externo se simulan. Corre con:
    DB_ENGINE=sqlite python manage.py test ai.test_assistant
"""
from datetime import timedelta
from unittest import mock

from django.core.cache import cache
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from ai import llm
from ai.assistant import drafts, intents, planner, text as tx
from ai.models import AssistantProposal
from config import testing
from config.errors import DomainError
from payments.models import Payment
from payments.tests import KEYS, wompi_data
from reviews.models import Review
from tutoring import scheduling, services
from tutoring.models import Post, PostResponse, RescheduleProposal, SessionParticipant, TutoringSession, WaitlistEntry
from accounts.models import FavoriteTutor


class IntentTests(APITestCase):
    """Qué acción se reconoce para frases típicas. Cada caso debe ir a la acción correcta, sin ambigüedad."""

    def test_common_phrases_map_to_the_right_action(self):
        cases = {
            'publica una clase de calculo el viernes a las 3': 'publish_offer',
            'quiero publicar una solicitud de programacion': 'publish_request',
            'cancela mi tutoria de fisica': 'cancel_session',
            'cancela mi publicacion de calculo': 'cancel_post',
            'entrego mi cupo de la clase de ingles': 'give_up_seat',
            'retira mi postulacion a la solicitud': 'withdraw_response',
            'acepta la solicitud de ana': 'answer_direct',
            'elige a ana para mi solicitud': 'choose_response',
            'quiero tomar la clase de guitarra': 'book_offer',
            'me quiero unir a la lista de espera': 'join_waitlist',
            'salir de la lista de espera': 'leave_waitlist',
            'agrega a ana a favoritos': 'favorite_add',
            'quita a ana de favoritos': 'favorite_remove',
            'pagar mi tutoria de calculo': 'pay',
            'dile a ana que llego tarde': 'send_message',
            'quiero reprogramar mi tutoria para el jueves': 'reschedule',
            'acepta el nuevo horario de la tutoria': 'reschedule_answer',
            'retira la propuesta de horario': 'reschedule_withdraw',
            'califica con 5 estrellas la tutoria de calculo': 'review_session',
            'confirma que la tutoria ya se hizo': 'confirm_session',
            'mis tutorias': 'list_sessions',
            'busco tutor de calculo mañana en la tarde': intents.SEARCH,
        }
        for phrase, expected in cases.items():
            self.assertEqual(intents.detect(tx.fold(phrase)), expected, phrase)

    def test_unknown_text_is_not_an_action(self):
        self.assertIsNone(intents.detect(tx.fold('hola que tal')))
        self.assertIsNone(intents.detect(''))


class ParsingTests(APITestCase):
    def test_clock_and_ranges(self):
        self.assertEqual(tx.parse_clock(tx.fold('a las 3 de la tarde')).hour, 15)
        self.assertEqual(tx.parse_clock(tx.fold('a las 9 de la manana')).hour, 9)
        self.assertEqual(tx.parse_clock(tx.fold('a las 8')).hour, 8)  # 7 a 11 sin periodo: mañana
        self.assertEqual(tx.parse_clock(tx.fold('a las 3')).hour, 15)  # 1 a 6 sin periodo: tarde
        self.assertEqual(tx.parse_clock(tx.fold('15:30')).minute, 30)
        self.assertIsNone(tx.parse_clock(tx.fold('para 4 personas')))
        start, end = tx.parse_range(tx.fold('de 3 a 5 de la tarde'))
        self.assertEqual((start.hour, end.hour), (15, 17))

    def test_duration_and_rating_and_ordinal(self):
        self.assertEqual(tx.parse_duration(tx.fold('por 2 horas')).seconds, 7200)
        self.assertEqual(tx.parse_duration(tx.fold('una hora')).seconds, 3600)
        self.assertIsNone(tx.parse_duration(tx.fold('a las 3')))
        self.assertEqual(tx.parse_duration(tx.fold('por 1 hora 20 mil')).seconds, 3600)
        self.assertEqual(tx.parse_duration(tx.fold('1h30')).seconds, 5400)
        self.assertEqual(tx.parse_rating(tx.fold('califica con 4 estrellas')), 4)
        self.assertEqual(tx.parse_rating(tx.fold('le doy 3/5')), 3)
        self.assertIsNone(tx.parse_rating(tx.fold('muy buena clase')))
        self.assertEqual(tx.parse_ordinal(tx.fold('la segunda')), 1)

    def test_message_body_needs_an_explicit_cue(self):
        self.assertEqual(tx.extract_body('escribe a ana: llego 5 min tarde'), 'llego 5 min tarde')
        self.assertEqual(tx.extract_body('dile a ana que llego tarde'), 'llego tarde')
        self.assertEqual(tx.extract_body('escribe a ana'), '')


@override_settings(**KEYS)
class AssistantBase(APITestCase):
    def setUp(self):
        cache.clear()
        self.calc = testing.subject('Cálculo diferencial')
        self.fisica = testing.subject('Física mecánica')
        self.ingles = testing.subject('Inglés')
        self.ana = testing.tutor('ana@unal.edu.co', [self.calc], name='Ana Calculo',
                                 slots=[(testing.in_days(1, 14), testing.in_days(1, 18))])
        self.beto = testing.tutor('beto@unal.edu.co', [self.fisica], name='Beto Fisica')
        self.me = testing.account('yo@unal.edu.co', 'Yo Estudiante')
        self.client.force_authenticate(self.me)
        self.wompi = mock.patch('payments.wompi.requests.get', return_value=wompi_data([])).start()
        self.addCleanup(mock.patch.stopall)

    def ask(self, text, draft=None, pick=None, user=None):
        if user is not None:
            self.client.force_authenticate(user)
        body = {'text': text}
        if draft:
            body['draft_token'] = draft
        if pick:
            body['pick'] = pick
        return self.client.post('/api/assistant/message/', body, format='json')

    def confirm(self, proposal_id):
        return self.client.post(f'/api/assistant/proposals/{proposal_id}/confirm/', format='json')

    def cancel(self, proposal_id):
        return self.client.post(f'/api/assistant/proposals/{proposal_id}/cancel/', format='json')

    def card(self, response):
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['type'], 'proposal', response.data)
        return response.data['card']


class ProposalAndConfirmationTests(AssistantBase):
    def test_publish_offer_is_proposed_not_saved_until_confirmed(self):
        before = Post.objects.count()
        self.client.force_authenticate(self.ana)  # solo un tutor activo puede publicar clases
        r = self.ask('publica una clase de cálculo mañana a las 3 de la tarde por 1 hora virtual por 25000 pesos')
        card = self.card(r)
        self.assertEqual(card['action'], 'publish_offer')
        self.assertEqual(Post.objects.count(), before)  # nada se guardó todavía
        self.assertEqual(card['amount'], 25000)
        labels = [d['label'] for d in card['details']]
        self.assertIn('Cuándo', labels)
        self.assertIn('Precio', labels)

    def test_tutor_can_publish_and_confirm_creates_exactly_one_post(self):
        self.client.force_authenticate(self.ana)
        card = self.card(self.ask('publica una clase de cálculo mañana a las 3 de la tarde por 1 hora virtual por 25000 pesos'))
        self.assertEqual(self.confirm(card['id']).status_code, 200)
        again = self.confirm(card['id'])  # idempotente: misma respuesta, sin segunda publicación
        self.assertEqual(again.status_code, 200)
        self.assertEqual(Post.objects.filter(author=self.ana, type=Post.Type.OFFER).count(), 1)

    def test_missing_data_is_asked_not_invented(self):
        self.client.force_authenticate(self.ana)
        r = self.ask('publica una clase de cálculo')
        self.assertEqual(r.data['type'], 'clarify')
        self.assertIn('día', r.data['message'])  # pregunta por la fecha, no inventa una
        self.assertTrue(r.data['draftToken'] if 'draftToken' in r.data else r.data['draft_token'])
        token = r.data.get('draft_token')
        r2 = self.ask('mañana a las 3 de la tarde por 1 hora gratis virtual', draft=token)
        self.assertEqual(r2.data['type'], 'proposal')
        self.assertEqual(r2.data['card']['action'], 'publish_offer')

    def test_publish_without_price_asks_for_it(self):
        self.client.force_authenticate(self.ana)
        r = self.ask('publica una clase de cálculo mañana a las 3 de la tarde por 1 hora virtual')
        self.assertEqual(r.data['type'], 'clarify')
        self.assertIn('cobras', r.data['message'])

    def test_bare_publish_is_ambiguous_and_offers_two_intents(self):
        r = self.ask('publicar tutoria')
        self.assertEqual(r.data['type'], 'options')
        picks = [o['pick'] for o in r.data['options']]
        self.assertEqual(picks, ['intent:publish_offer', 'intent:publish_request'])

    def test_cancel_card_changes_nothing(self):
        session = testing.scheduled_session(self.ana, self.me, price=0)
        card = self.card(self.ask('cancela mi tutoría de cálculo'))
        self.assertEqual(card['action'], 'cancel_session')
        self.assertEqual(self.cancel(card['id']).status_code, 200)
        session.refresh_from_db()
        self.assertEqual(session.status, TutoringSession.Status.SCHEDULED)
        self.assertEqual(self.confirm(card['id']).status_code, 409)  # cancelada no se confirma

    def test_confirm_cancels_the_session_and_is_idempotent(self):
        session = testing.scheduled_session(self.ana, self.me, price=0)
        card = self.card(self.ask('cancela mi tutoría de cálculo'))
        self.assertEqual(self.confirm(card['id']).status_code, 200)
        self.assertEqual(self.confirm(card['id']).status_code, 200)  # repetir no falla ni vuelve a ejecutar
        session.refresh_from_db()
        self.assertEqual(session.status, TutoringSession.Status.CANCELLED)

    def test_proposal_belongs_to_its_owner(self):
        session = testing.scheduled_session(self.ana, self.me, price=0)
        card = self.card(self.ask('cancela mi tutoría de cálculo'))
        self.client.force_authenticate(self.beto)
        self.assertEqual(self.confirm(card['id']).status_code, 404)
        self.assertEqual(self.cancel(card['id']).status_code, 404)
        self.client.force_authenticate(self.me)
        session.refresh_from_db()
        self.assertEqual(session.status, TutoringSession.Status.SCHEDULED)

    def test_expired_proposal_is_not_executed(self):
        testing.scheduled_session(self.ana, self.me, price=0)
        card = self.card(self.ask('cancela mi tutoría de cálculo'))
        AssistantProposal.objects.filter(pk=card['id']).update(expires_at=timezone.now() - timedelta(minutes=1))
        r = self.confirm(card['id'])
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.data['code'], 'EXPIRED')
        self.assertEqual(AssistantProposal.objects.get(pk=card['id']).status, AssistantProposal.Status.EXPIRED)

    def test_clear_history_removes_proposals(self):
        testing.scheduled_session(self.ana, self.me, price=0)
        card = self.card(self.ask('cancela mi tutoría de cálculo'))
        self.assertEqual(self.client.delete('/api/assistant/history/').status_code, 204)
        self.assertFalse(AssistantProposal.objects.filter(account=self.me).exists())
        self.assertEqual(self.confirm(card['id']).status_code, 404)


class DisambiguationTests(AssistantBase):
    def test_several_matches_show_options_and_a_pick_continues(self):
        testing.scheduled_session(self.ana, self.me, days=2, price=0)
        testing.scheduled_session(self.beto, self.me, days=3, price=0)
        r = self.ask('cancela mi tutoría')
        self.assertEqual(r.data['type'], 'options')
        self.assertEqual(len(r.data['options']), 2)
        pick = r.data['options'][0]['pick']
        self.assertTrue(pick.startswith('session:'))
        r2 = self.ask(r.data['options'][0]['label'], draft=r.data['draft_token'], pick=pick)
        self.assertEqual(r2.data['type'], 'proposal')

    def test_forged_pick_is_not_a_real_entity(self):
        mine = testing.scheduled_session(self.ana, self.me, days=2, price=0)
        mine2 = testing.scheduled_session(self.beto, self.me, days=3, price=0)
        stranger = testing.scheduled_session(self.beto, testing.account('x@unal.edu.co', 'X'), days=4, price=0)
        r = self.ask('cancela mi tutoría')
        self.assertEqual(r.data['type'], 'options')
        r2 = self.ask('x', draft=r.data['draft_token'], pick=f'session:{stranger.pk}')
        # una tutoría ajena no está entre las opciones del usuario: nunca llega a una tarjeta
        self.assertNotEqual(r2.data['type'], 'proposal')
        stranger.refresh_from_db()
        self.assertEqual(stranger.status, TutoringSession.Status.SCHEDULED)
        self.assertIn(mine.pk, [int(o['pick'].split(':')[1]) for o in r.data['options']])
        self.assertIn(mine2.pk, [int(o['pick'].split(':')[1]) for o in r.data['options']])

    def test_tampered_draft_is_ignored(self):
        self.client.post('/api/assistant/message/', {'text': 'cancela mi tutoría', 'draft_token': 'no-es-firma'},
                         format='json')
        r = self.client.post('/api/assistant/message/', {'text': 'mis tutorias', 'draft_token': 'no-es-firma'},
                             format='json')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['type'], 'message')

    def test_pick_without_a_draft_is_refused(self):
        r = self.client.post('/api/assistant/message/', {'text': 'x', 'pick': 'session:1'}, format='json')
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.data['code'], 'STALE')


class ActionTests(AssistantBase):
    def test_book_free_offer_then_confirm_enrolls_the_learner(self):
        offer = testing.offer(self.ana, subj=self.calc, days=2, hour=10, price=0)
        card = self.card(self.ask('quiero tomar la clase de cálculo'))
        self.assertEqual(card['action'], 'book_offer')
        self.assertEqual(self.confirm(card['id']).status_code, 200)
        self.assertTrue(TutoringSession.objects.filter(post=offer, participants__account=self.me).exists())

    def test_priced_offer_without_wompi_is_not_booked(self):
        with override_settings(WOMPI_PUBLIC_KEY='', WOMPI_PRIVATE_KEY=''):
            testing.offer(self.ana, subj=self.calc, days=2, hour=10, price=20000)
            r = self.ask('quiero tomar la clase de cálculo')
            self.assertEqual(r.data['type'], 'message')
            self.assertFalse(PostResponse.objects.filter(responder=self.me).exists())

    def test_priced_offer_sends_to_payment_without_reserving_a_seat(self):
        offer = testing.offer(self.ana, subj=self.calc, days=2, hour=10, price=20000)
        card = self.card(self.ask('quiero tomar la clase de cálculo'))
        self.assertEqual(card['action'], 'book_offer')
        self.assertTrue(card['checkout'])
        r = self.confirm(card['id'])
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['type'], 'checkout')
        self.assertTrue(r.data['checkout_url'].startswith('https://checkout.wompi.co/'))
        # No se toma el cupo ni se agenda nada antes de que Wompi apruebe el pago.
        self.assertFalse(PostResponse.objects.filter(responder=self.me, post=offer).exists())
        self.assertFalse(TutoringSession.objects.filter(post=offer).exists())

    def test_pay_returns_a_wompi_link_and_charges_nothing(self):
        session = testing.scheduled_session(self.ana, self.me, days=2, price=20000, paid=False)
        card = self.card(self.ask('pagar mi tutoría de cálculo'))
        self.assertTrue(card['checkout'])
        self.assertEqual(card['action'], 'pay')
        r = self.confirm(card['id'])
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['type'], 'checkout')
        self.assertTrue(r.data['checkout_url'].startswith('https://checkout.wompi.co/'))
        self.assertFalse(Payment.objects.filter(session=session, status=Payment.Status.APPROVED).exists())

    def test_pay_a_chosen_request_response_goes_to_wompi(self):
        request_post = services.create_post(self.me, {
            'type': Post.Type.REQUEST, 'subject': self.calc, 'title': 'Solicitud de cálculo', 'description': '',
            'modality': Post.Modality.VIRTUAL, 'place': '', 'price': 20000, 'capacity': 1,
            'starts_at': testing.in_days(3, 10), 'ends_at': testing.in_days(3, 11)})
        response = services.respond(self.ana, request_post.pk,
                                    'Puedo ayudarte con cálculo diferencial y ejercicios', charge=False)
        self.client.force_authenticate(self.me)
        card = self.card(self.ask('pagar la solicitud de cálculo'))
        self.assertEqual(card['action'], 'pay')
        self.assertTrue(card['checkout'])
        r = self.confirm(card['id'])
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['type'], 'checkout')
        self.assertTrue(r.data['checkout_url'].startswith('https://checkout.wompi.co/'))
        # Pagar no agenda nada por sí mismo: el cupo se confirma cuando Wompi aprueba.
        self.assertFalse(TutoringSession.objects.filter(post=request_post).exists())
        response.refresh_from_db()
        self.assertEqual(response.status, PostResponse.Status.PENDING)

    def test_withdraw_pending_response(self):
        request_post = services.create_post(self.me, {
            'type': Post.Type.REQUEST, 'subject': self.calc, 'title': 'Solicitud de cálculo', 'description': '',
            'modality': Post.Modality.VIRTUAL, 'place': '', 'price': 20000, 'capacity': 1,
            'starts_at': testing.in_days(3, 10), 'ends_at': testing.in_days(3, 11)})
        self.client.force_authenticate(self.ana)
        services.respond(self.ana, request_post.pk, 'Puedo ayudarte con cálculo diferencial y ejercicios')
        self.client.force_authenticate(self.ana)
        card = self.card(self.ask('retira mi postulación a la solicitud de cálculo'))
        self.assertEqual(card['action'], 'withdraw_response')
        self.assertEqual(self.confirm(card['id']).status_code, 200)
        self.assertTrue(PostResponse.objects.filter(responder=self.ana, status=PostResponse.Status.WITHDRAWN).exists())

    def test_waitlist_join_and_leave(self):
        offer = testing.offer(self.ana, subj=self.calc, days=2, hour=10, capacity=1, price=0)
        services.respond(testing.account('llena@unal.edu.co', 'Llena'), offer.pk, '')  # llena el cupo
        card = self.card(self.ask('quiero entrar a la lista de espera de la clase de cálculo'))
        self.assertEqual(card['action'], 'join_waitlist')
        self.assertEqual(self.confirm(card['id']).status_code, 200)
        self.assertTrue(WaitlistEntry.objects.filter(post=offer, account=self.me,
                                                     status=WaitlistEntry.Status.WAITING).exists())
        card2 = self.card(self.ask('salir de la lista de espera de cálculo'))
        self.assertEqual(card2['action'], 'leave_waitlist')
        self.assertEqual(self.confirm(card2['id']).status_code, 200)

    def test_favorite_add_and_remove(self):
        card = self.card(self.ask('agrega a Ana Calculo a favoritos'))
        self.assertEqual(card['action'], 'favorite_add')
        self.assertEqual(self.confirm(card['id']).status_code, 200)
        self.assertTrue(FavoriteTutor.objects.filter(account=self.me, tutor=self.ana).exists())
        card2 = self.card(self.ask('quita a Ana de favoritos'))
        self.assertEqual(card2['action'], 'favorite_remove')
        self.assertEqual(self.confirm(card2['id']).status_code, 200)
        self.assertFalse(FavoriteTutor.objects.filter(account=self.me, tutor=self.ana).exists())

    def test_favorite_needs_a_name(self):
        r = self.ask('agrega a favoritos')
        self.assertEqual(r.data['type'], 'clarify')

    def test_send_message_asks_for_body_then_sends(self):
        session = testing.scheduled_session(self.ana, self.me, days=2, price=0)
        r = self.ask('escribe en el chat de la tutoría de cálculo')
        self.assertEqual(r.data['type'], 'clarify')
        r2 = self.ask('llego cinco minutos tarde', draft=r.data['draft_token'])
        self.assertEqual(r2.data['type'], 'proposal')
        self.assertEqual(r2.data['card']['action'], 'send_message')
        self.assertEqual(self.confirm(r2.data['card']['id']).status_code, 200)
        self.assertTrue(session.messages.filter(body='llego cinco minutos tarde').exists())

    def test_contact_data_in_a_message_is_masked(self):
        testing.scheduled_session(self.ana, self.me, days=2, price=0)
        card = self.card(self.ask('dile a Ana que escriba a ana@gmail.com'))
        self.assertEqual(card['action'], 'send_message')
        self.assertEqual(self.confirm(card['id']).status_code, 200)
        msg = TutoringSession.objects.get().messages.get()
        self.assertNotIn('@', msg.body)

    def test_reschedule_proposal_needs_a_date_and_an_hour(self):
        session = testing.scheduled_session(self.ana, self.me, days=3, price=0)
        r = self.ask('quiero reprogramar la tutoría de cálculo')
        self.assertEqual(r.data['type'], 'clarify')
        r2 = self.ask('mañana a las 4 de la tarde', draft=r.data['draft_token'])
        self.assertEqual(r2.data['type'], 'proposal')
        self.assertEqual(self.confirm(r2.data['card']['id']).status_code, 200)
        self.assertTrue(RescheduleProposal.objects.filter(session=session, status=RescheduleProposal.Status.PENDING).exists())

    def test_answer_reschedule_by_the_other_party(self):
        session = testing.scheduled_session(self.ana, self.me, days=3, price=0)
        scheduling.propose_reschedule(self.me, session.pk, timezone.now() + timedelta(days=5),
                                      timezone.now() + timedelta(days=5, hours=1))
        self.client.force_authenticate(self.ana)
        card = self.card(self.ask('acepta el nuevo horario de la tutoría de cálculo'))
        self.assertEqual(card['action'], 'reschedule_answer')
        self.assertEqual(self.confirm(card['id']).status_code, 200)
        session.refresh_from_db()
        self.assertEqual(RescheduleProposal.objects.get(session=session).status, RescheduleProposal.Status.ACCEPTED)

    def test_review_needs_a_completed_session_and_a_rating(self):
        session = testing.scheduled_session(self.ana, self.me, days=2, price=0)
        session.status = TutoringSession.Status.COMPLETED
        session.save(update_fields=['status'])
        Post.objects.filter(pk=session.post_id).update(starts_at=timezone.now() - timedelta(hours=3),
                                                       ends_at=timezone.now() - timedelta(hours=2))
        r = self.ask('quiero calificar la tutoría de cálculo')
        self.assertEqual(r.data['type'], 'clarify')
        r2 = self.ask('4 estrellas: muy clara', draft=r.data['draft_token'])
        self.assertEqual(r2.data['type'], 'proposal')
        self.assertEqual(self.confirm(r2.data['card']['id']).status_code, 200)
        self.assertTrue(Review.objects.filter(session=session, reviewer=self.me, rating=4).exists())

    def test_cancel_own_post(self):
        post = testing.offer(self.ana, subj=self.calc, days=4, hour=9, price=0)
        self.client.force_authenticate(self.ana)
        card = self.card(self.ask('retira mi publicación de cálculo'))
        self.assertEqual(card['action'], 'cancel_post')
        self.assertEqual(self.confirm(card['id']).status_code, 200)
        post.refresh_from_db()
        self.assertEqual(post.status, Post.Status.CANCELLED)

    def test_give_up_seat_frees_the_seat(self):
        session = testing.scheduled_session(self.ana, self.me, days=3, price=0)
        card = self.card(self.ask('entrego mi cupo de la clase de cálculo'))
        self.assertEqual(card['action'], 'give_up_seat')
        self.assertEqual(self.confirm(card['id']).status_code, 200)
        self.assertFalse(SessionParticipant.objects.filter(session=session, account=self.me).exists())

    def test_accept_and_reject_direct_request(self):
        req = services.create_direct_request(self.me, self.ana, {
            'subject': self.calc, 'title': 'Pido ayuda', 'description': '', 'modality': Post.Modality.VIRTUAL,
            'place': '', 'price': 0, 'starts_at': testing.in_days(1, 15), 'ends_at': testing.in_days(1, 16)})
        self.client.force_authenticate(self.ana)
        r = self.ask('rechaza la solicitud directa de cálculo')
        card = self.card(r)
        self.assertEqual(card['action'], 'answer_direct')
        self.assertEqual(self.confirm(card['id']).status_code, 200)
        req.refresh_from_db()
        self.assertEqual(req.status, Post.Status.DECLINED)

    def test_search_reuses_the_existing_rag_engine(self):
        r = self.ask('busco tutor de cálculo')
        self.assertEqual(r.data['type'], 'search')
        self.assertIn('tutors', r.data)
        self.assertIn('Ana Calculo', [t['full_name'] for t in r.data['tutors']])


class ModelFallbackTests(AssistantBase):
    def test_model_can_only_suggest_a_known_action(self):
        with override_settings(AI_API_KEY='k', AI_BASE_URL='https://example.test/v1'):
            with mock.patch('ai.assistant.service.llm.complete_json', return_value={'intent': 'delete_database'}):
                r = self.ask('haz algo raro con mis cosas')
        self.assertEqual(r.data['type'], 'message')  # acción desconocida: ayuda, nada se ejecuta

    def test_model_suggestion_still_goes_through_the_planner(self):
        testing.scheduled_session(self.ana, self.me, days=2, price=0)
        with override_settings(AI_API_KEY='k', AI_BASE_URL='https://example.test/v1'):
            with mock.patch('ai.assistant.service.llm.complete_json', return_value={'intent': 'cancel_session'}):
                r = self.ask('ya no podré asistir a eso')  # las reglas no la reconocen
        # El modelo solo sugiere la acción. Como la frase tiene palabras que no nombran nada, el planificador
        # no adivina: muestra la tutoría para que la persona la elija. Nunca ejecuta.
        self.assertEqual(r.data['type'], 'options')
        self.assertTrue(all(o['pick'].startswith('session:') for o in r.data['options']))
        self.assertFalse(AssistantProposal.objects.filter(account=self.me).exists())

    def test_no_key_means_no_model_call(self):
        with mock.patch('ai.assistant.service.llm.complete_json') as call:
            self.ask('hola qué tal')
        call.assert_not_called()

    def test_model_failure_falls_back_to_help(self):
        with override_settings(AI_API_KEY='k', AI_BASE_URL='https://example.test/v1'):
            with mock.patch('ai.assistant.service.llm.complete_json', side_effect=llm.LLMUnavailable('x')):
                r = self.ask('hola qué tal')
        self.assertEqual(r.data['type'], 'message')


class PlannerUnitTests(AssistantBase):
    def test_draft_round_trip_and_expiry(self):
        token = drafts.dump({'intent': 'send_message', 'slots': {'entity': 'session:1'}})
        self.assertEqual(drafts.load(token)['intent'], 'send_message')
        self.assertIsNone(drafts.load('basura'))
        self.assertIsNone(drafts.load(None))

    def test_every_planner_is_registered_as_plannable(self):
        self.assertEqual(set(planner.PLANNERS), planner.PLANNABLE)


class RemainingActionTests(AssistantBase):
    def _request_with_response(self):
        """Solicitud abierta de self.me con una postulación pendiente de self.ana (tutora)."""
        req = services.create_post(self.me, {
            'type': Post.Type.REQUEST, 'subject': self.calc, 'title': 'Solicitud de cálculo', 'description': '',
            'modality': Post.Modality.VIRTUAL, 'place': '', 'price': 0, 'capacity': 1,
            'starts_at': testing.in_days(3, 10), 'ends_at': testing.in_days(3, 11)})
        services.respond(self.ana, req.pk, 'Puedo ayudarte con cálculo diferencial y ejercicios')
        return req

    def test_choose_a_response_on_my_open_request(self):
        req = self._request_with_response()
        card = self.card(self.ask('elige a Ana para mi solicitud de cálculo'))
        self.assertEqual(card['action'], 'choose_response')
        self.assertEqual(self.confirm(card['id']).status_code, 200)
        req.refresh_from_db()
        self.assertEqual(req.responses.get(responder=self.ana).status, PostResponse.Status.ACCEPTED)

    def test_list_sessions_is_a_plain_answer(self):
        testing.scheduled_session(self.ana, self.me, days=2, price=0)
        r = self.ask('mis tutorías')
        self.assertEqual(r.data['type'], 'message')
        self.assertIn('Cálculo diferencial', r.data['message'])
        self.assertFalse(AssistantProposal.objects.exists())

    def test_confirm_a_finished_session_needs_the_time_to_have_started(self):
        session = testing.scheduled_session(self.ana, self.me, days=2, price=0)
        self.assertEqual(self.ask('confirma que la tutoría ya se hizo').data['type'], 'message')
        # En curso: ya empezó y todavía no termina. Una tutoría ya terminada se cierra sola como realizada.
        Post.objects.filter(pk=session.post_id).update(starts_at=timezone.now() - timedelta(minutes=30),
                                                       ends_at=timezone.now() + timedelta(minutes=30))
        card = self.card(self.ask('confirma que la tutoría ya se hizo'))
        self.assertEqual(card['action'], 'confirm_session')
        self.assertEqual(self.confirm(card['id']).status_code, 200)

    def test_in_person_publish_asks_for_the_place_then_proposes(self):
        self.client.force_authenticate(self.ana)
        r = self.ask('publica una clase de cálculo mañana a las 9 de la mañana por 2 horas a 20 mil presencial')
        self.assertEqual(r.data['type'], 'clarify')
        self.assertIn('lugar', r.data['message'])
        r2 = self.ask('Biblioteca Central, sala 3', draft=r.data['draft_token'])
        self.assertEqual(r2.data['type'], 'proposal')
        self.assertEqual(r2.data['card']['action'], 'publish_offer')
        self.assertEqual(self.confirm(r2.data['card']['id']).status_code, 200)
        post = Post.objects.get(author=self.ana, type=Post.Type.OFFER)
        self.assertEqual(post.place, 'Biblioteca Central, sala 3')
        self.assertEqual(post.price, 20000)
        self.assertEqual(post.ends_at - post.starts_at, timedelta(hours=2))

    def test_pay_a_pending_session(self):
        session = testing.scheduled_session(self.ana, self.me, days=2, price=20000, paid=False)
        card = self.card(self.ask('pagar mi tutoría de cálculo'))
        self.assertEqual(card['action'], 'pay')
        r = self.confirm(card['id'])
        self.assertEqual(r.data['type'], 'checkout')
        self.assertFalse(Payment.objects.filter(session=session, status=Payment.Status.APPROVED).exists())

    def test_a_proposal_for_a_past_slot_is_refused(self):
        self.client.force_authenticate(self.ana)
        r = self.ask('publica una clase de cálculo ayer a las 9 de la mañana por 1 hora gratis virtual')
        self.assertIn(r.data['type'], ('message', 'clarify', 'proposal'))
        if r.data['type'] == 'proposal':
            self.assertEqual(self.confirm(r.data['card']['id']).status_code, 400)


class LastActionTests(AssistantBase):
    def test_withdraw_my_reschedule_proposal(self):
        session = testing.scheduled_session(self.ana, self.me, days=3, price=0)
        scheduling.propose_reschedule(self.me, session.pk, timezone.now() + timedelta(days=5),
                                      timezone.now() + timedelta(days=5, hours=1))
        card = self.card(self.ask('retira la propuesta de horario de la tutoría de cálculo'))
        self.assertEqual(card['action'], 'reschedule_withdraw')
        self.assertEqual(self.confirm(card['id']).status_code, 200)
        self.assertEqual(RescheduleProposal.objects.get(session=session).status, RescheduleProposal.Status.CANCELLED)

    def test_publish_a_request_asks_for_price_total(self):
        r = self.ask('quiero publicar una solicitud de cálculo mañana a las 3 de la tarde por 1 hora virtual')
        self.assertEqual(r.data['type'], 'clarify')
        self.assertIn('total', r.data['message'])
        r2 = self.ask('30 mil', draft=r.data['draft_token'])
        self.assertEqual(r2.data['type'], 'proposal')
        self.assertEqual(r2.data['card']['action'], 'publish_request')
        self.assertEqual(self.confirm(r2.data['card']['id']).status_code, 200)
        req = Post.objects.get(author=self.me, type=Post.Type.REQUEST)
        self.assertEqual((req.price, req.capacity), (30000, 1))


class DraftInterruptionTests(AssistantBase):
    def test_an_explicit_search_starts_a_new_query_even_with_a_pending_draft(self):
        self.client.force_authenticate(self.ana)
        r = self.ask('publica una clase de cálculo')
        self.assertEqual(r.data['type'], 'clarify')
        r2 = self.ask('busco tutor de física', draft=r.data['draft_token'])
        self.assertEqual(r2.data['type'], 'search')


class FreeClassPublishTests(AssistantBase):
    """«Gratis» publica con precio 0; el ejecutor acepta 0 y rechaza montos entre 1 y 1999."""

    def _draft_free_class(self):
        self.client.force_authenticate(self.ana)
        first = self.ask('publica una clase de cálculo mañana a las 3 de la tarde por 1 hora')
        return self.ask('gratis virtual', draft=first.data['draft_token'])

    def test_gratis_proposes_price_zero(self):
        card = self.card(self._draft_free_class())
        self.assertEqual(card['action'], 'publish_offer')
        self.assertEqual(card['amount'], None)
        self.assertTrue(any('sin pago' in line.lower() or 'wompi' in line.lower() for line in card['consequences']),
                        card['consequences'])

    def test_confirming_a_gratis_request_publishes_with_zero(self):
        card = self.card(self._draft_free_class())
        self.assertEqual(self.confirm(card['id']).status_code, 200)
        self.assertEqual(Post.objects.get(author=self.ana, type=Post.Type.OFFER).price, 0)

    def test_price_prompt_mentions_free_option(self):
        self.client.force_authenticate(self.ana)
        r = self.ask('publica una clase de cálculo mañana a las 3 de la tarde por 1 hora virtual')
        self.assertEqual(r.data['type'], 'clarify')
        self.assertIn('Gratis', r.data['message'])
        self.assertIn('$2.000', r.data['message'])

    def test_executor_accepts_zero_and_refuses_1500(self):
        from ai.assistant import executors
        args = {'kind': 'offer', 'subject_id': self.calc.pk, 'title': 'Clase de cálculo', 'modality': 'VIRTUAL',
                'place': '', 'price': 0, 'capacity': 1,
                'starts_at': testing.in_days(1, 15).isoformat(), 'ends_at': testing.in_days(1, 16).isoformat()}
        executors.EXECUTORS['publish_offer'](self.ana, args)
        self.assertEqual(Post.objects.get(author=self.ana).price, 0)
        bad = {**args, 'price': 1500}
        with self.assertRaises(DomainError) as raised:
            executors.EXECUTORS['publish_offer'](self.ana, bad)
        self.assertEqual(raised.exception.code, 'PRICE_RANGE')
