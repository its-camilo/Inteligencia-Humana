"""Chat de una tutoría y filtro de datos sensibles.

Corre con: python manage.py test tutoring
"""
from django.core.cache import cache
from rest_framework.test import APITestCase

from config import testing
from tutoring import chat, services
from tutoring.models import SessionMessage


class MaskSensitiveTests(APITestCase):
    def mask(self, text):
        return chat.mask_sensitive(text)

    def test_plain_text_is_untouched(self):
        for text in ('Nos vemos en el salón 101 a las 10:30', 'Trae el taller 3 y la calculadora',
                     'La clase es el 2026-12-14', 'son $25.000 en total', 'Edificio 453, piso 2'):
            self.assertEqual(self.mask(text), (text, False), text)

    def test_colombian_mobile_numbers_in_common_formats(self):
        for number in ('3001234567', '300 123 4567', '300-123-4567', '+57 300 123 4567', '(300) 123 4567', '300.123.4567'):
            clean, changed = self.mask(f'Escríbeme al {number} porfa')
            self.assertTrue(changed, number)
            self.assertEqual(clean, 'Escríbeme al [número oculto] porfa', number)

    def test_email_addresses(self):
        self.assertEqual(self.mask('Mi correo es juan.perez+x@unal.edu.co gracias'),
                         ('Mi correo es [correo oculto] gracias', True))

    def test_card_numbers_get_their_own_label(self):
        self.assertEqual(self.mask('Tarjeta 4111 1111 1111 1111 vence 12/28'),
                         ('Tarjeta [número de tarjeta oculto] vence 12/28', True))

    def test_id_numbers(self):
        self.assertEqual(self.mask('Mi cédula es 1020304050')[0], 'Mi cédula es [número oculto]')

    def test_messaging_and_social_links(self):
        for link in ('https://wa.me/573001234567', 'wa.me/573001234567', 'https://t.me/usuario',
                     'www.instagram.com/yo', 'https://chat.whatsapp.com/AbCdEf'):
            clean, changed = self.mask(f'Hablemos por {link} mejor')
            self.assertTrue(changed, link)
            self.assertEqual(clean, 'Hablemos por [enlace oculto] mejor', link)

    def test_passwords_and_pins_are_hidden_but_the_label_stays(self):
        self.assertEqual(self.mask('mi contraseña es Secreta123!')[0], 'mi contraseña es [dato privado oculto]')
        self.assertEqual(self.mask('clave: abc123')[0], 'clave: [dato privado oculto]')
        self.assertEqual(self.mask('el PIN 4821 no lo compartas')[0], 'el PIN [dato privado oculto] no lo compartas')

    def test_several_kinds_in_one_message(self):
        clean, changed = self.mask('Llámame al 3001234567 o escribe a a@b.co')
        self.assertTrue(changed)
        self.assertNotIn('3001234567', clean)
        self.assertNotIn('a@b.co', clean)

    def test_meeting_links_for_the_class_are_not_hidden(self):
        text = 'El enlace es https://meet.google.com/abc-defg-hij'
        self.assertEqual(self.mask(text), (text, False))

    def test_masking_is_idempotent(self):
        once, _ = self.mask('Escríbeme al 3001234567')
        self.assertEqual(self.mask(once), (once, False))


class ChatApiTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.tutor = testing.tutor('tutor@unal.edu.co', name='Tutora Uno')
        self.learner = testing.account('aprendiz@unal.edu.co', 'Aprendiz Uno')
        self.session = testing.scheduled_session(self.tutor, self.learner)
        self.url = f'/api/sessions/{self.session.pk}/messages/'

    def send(self, user, body):
        self.client.force_authenticate(user)
        return self.client.post(self.url, {'body': body}, format='json')

    def test_participants_exchange_messages(self):
        self.assertEqual(self.send(self.learner, 'Hola, ¿qué llevo?').status_code, 201)
        self.assertEqual(self.send(self.tutor, 'Tu taller de límites.').status_code, 201)
        self.client.force_authenticate(self.learner)
        rows = self.client.get(self.url).data
        self.assertEqual([r['body'] for r in rows], ['Hola, ¿qué llevo?', 'Tu taller de límites.'])
        self.assertEqual([r['mine'] for r in rows], [True, False])
        self.assertEqual(rows[1]['sender_name'], 'Tutora Uno')

    def test_sensitive_data_is_never_stored_and_the_sender_is_told(self):
        r = self.send(self.learner, 'Mi número es 3001234567')
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.data['body'], 'Mi número es [número oculto]')
        self.assertTrue(r.data['was_filtered'])
        self.assertIn('Ocultamos datos personales', r.data['notice'])
        self.assertNotIn('3001234567', SessionMessage.objects.get().body)

    def test_clean_message_has_no_notice(self):
        r = self.send(self.learner, 'Nos vemos a las 10')
        self.assertEqual((r.data['notice'], r.data['was_filtered']), ('', False))

    def test_outsiders_can_neither_read_nor_write(self):
        self.send(self.learner, 'Hola')
        outsider = testing.account('intruso@unal.edu.co')
        self.assertEqual(self.send(outsider, 'Hola').status_code, 403)
        self.client.force_authenticate(outsider)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(SessionMessage.objects.count(), 1)

    def test_anonymous_cannot_read_or_write(self):
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(self.url).status_code, 401)
        self.assertEqual(self.client.post(self.url, {'body': 'x'}, format='json').status_code, 401)

    def test_empty_and_too_long_messages_are_refused(self):
        for body in ('', '   ', None):
            self.assertEqual(self.send(self.learner, body).status_code, 400, repr(body))
        self.assertEqual(self.send(self.learner, 'a' * 501).status_code, 400)
        self.assertEqual(self.send(self.learner, 'a' * 500).status_code, 201)

    def test_polling_returns_only_new_messages(self):
        first = self.send(self.learner, 'uno').data['id']
        self.send(self.tutor, 'dos')
        self.client.force_authenticate(self.learner)
        rows = self.client.get(self.url, {'after': first}).data
        self.assertEqual([r['body'] for r in rows], ['dos'])
        self.assertEqual(self.client.get(self.url, {'after': 'x'}).status_code, 200)

    def test_history_is_capped_to_the_latest_page_in_order(self):
        for i in range(chat.PAGE + 5):
            SessionMessage.objects.create(session=self.session, sender=self.learner, body=f'm{i}')
        self.client.force_authenticate(self.tutor)
        rows = self.client.get(self.url).data
        self.assertEqual(len(rows), chat.PAGE)
        self.assertEqual(rows[-1]['body'], f'm{chat.PAGE + 4}')
        self.assertEqual(rows[0]['body'], 'm5')

    def test_chat_closes_when_the_session_is_cancelled_but_history_stays_readable(self):
        self.send(self.learner, 'Hola')
        services.cancel_session(self.tutor, self.session.pk)
        r = self.send(self.learner, 'otra vez')
        self.assertEqual((r.status_code, r.data['code']), (400, 'CHAT_CLOSED'))
        self.client.force_authenticate(self.learner)
        self.assertEqual(len(self.client.get(self.url).data), 1)

    def test_chat_closes_when_the_session_is_completed(self):
        testing.move_to_past(self.session)
        from tutoring import lifecycle
        lifecycle.complete_due_sessions()
        self.assertEqual(self.send(self.learner, 'gracias').data['code'], 'CHAT_CLOSED')

    def test_unknown_session_is_404(self):
        self.client.force_authenticate(self.learner)
        self.assertEqual(self.client.get('/api/sessions/99999/messages/').status_code, 404)

    def test_group_class_chat_is_shared_by_all_participants(self):
        post = testing.offer(self.tutor, days=6, capacity=3)
        a, b = testing.account('b@unal.edu.co', 'Bea'), testing.account('c@unal.edu.co', 'Cris')
        services.respond(a, post.pk, '')
        services.respond(b, post.pk, '')
        group = post.sessions.get()
        self.client.force_authenticate(a)
        self.client.post(f'/api/sessions/{group.pk}/messages/', {'body': 'Hola grupo'}, format='json')
        self.client.force_authenticate(b)
        self.assertEqual([m['body'] for m in self.client.get(f'/api/sessions/{group.pk}/messages/').data], ['Hola grupo'])
