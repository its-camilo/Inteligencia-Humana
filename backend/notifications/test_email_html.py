"""Renderizado HTML de correos: escapes y multipart."""
from django.test import TestCase, override_settings

from config import testing
from notifications import email_render, messages
from notifications.models import Notification
from payments import payout_messages
from payments.models import PayoutRequest

GMAIL = dict(APP_URL='https://app.example')


@override_settings(**GMAIL)
class EmailEscapeTests(TestCase):
    def test_user_content_is_escaped_in_html(self):
        html = email_render.render_transactional(
            greeting='Hola <b>evil</b>,',
            headline_title='Título & más',
            headline_lead='Lead "quoted"',
            tone='scheduled',
            rows=[{'label': 'Tutoría', 'value': '<script>alert(1)</script>'}],
            cta_url='https://app.example/mis-tutorias',
        )
        self.assertIn('&lt;script&gt;', html)
        self.assertIn('&lt;b&gt;evil', html)
        self.assertIn('Título &amp; más', html)
        self.assertNotIn('<script>alert', html)

    def test_tutoring_render_keeps_plain_and_adds_html(self):
        tutor = testing.tutor('t@unal.edu.co', name='Ana')
        learner = testing.account('a@unal.edu.co', 'Beto <test>')
        session = testing.scheduled_session(tutor, learner, days=4)
        session.post.title = 'Álgebra & cálculo'
        session.post.save(update_fields=['title'])
        n = Notification.objects.filter(session=session, kind=Notification.Kind.CONFIRMATION,
                                        recipient=learner).get()
        subject, text, html = messages.render(n)
        self.assertIn('Álgebra & cálculo', text)
        self.assertIn('Álgebra & cálculo', subject)
        self.assertIn('Álgebra &amp; cálculo', html)
        self.assertIn('https://app.example/mis-tutorias', html)

    def test_payout_messages_include_html(self):
        tutor = testing.tutor('t@unal.edu.co')
        learner = testing.account('a@unal.edu.co')
        session = testing.scheduled_session(tutor, learner, days=1)
        payout = PayoutRequest(session=session, tutor=tutor, amount=25000, tutor_amount=17500,
                               status=PayoutRequest.Status.APPROVED)
        msg = payout_messages.for_tutor(payout, PayoutRequest.Status.APPROVED)
        self.assertIn('Inteligencia Humana', msg.text)
        self.assertIn('<html', msg.html.lower())
        self.assertIn('$25.000 COP', msg.html)


class GmailMultipartTests(TestCase):
    def test_plain_only_when_no_html(self):
        from email import message_from_bytes

        import base64
        from email.message import EmailMessage

        msg = EmailMessage()
        msg.set_content('solo texto')
        self.assertFalse(msg.is_multipart())
        msg.add_alternative('<p>h</p>', subtype='html')
        raw = message_from_bytes(msg.as_bytes())
        self.assertTrue(raw.is_multipart())
        types = {p.get_content_type() for p in raw.get_payload()}
        self.assertEqual(types, {'text/plain', 'text/html'})