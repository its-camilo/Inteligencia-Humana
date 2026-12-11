"""Pruebas de manage.py send_ops_alert."""
from io import StringIO
from unittest import mock

from django.core.management import CommandError, call_command
from django.test import SimpleTestCase, override_settings

from notifications import gmail

GMAIL = {
    'GMAIL_SENDER': 'tutorias@test.example',
    'GMAIL_CLIENT_ID': 'cid',
    'GMAIL_CLIENT_SECRET': 'secret',
    'GMAIL_REFRESH_TOKEN': 'refresh',
}


@override_settings(**GMAIL, ALERT_EMAIL='ops@unal.edu.co, admin@unal.edu.co')
class SendOpsAlertTests(SimpleTestCase):
    def test_requires_recipients(self):
        with override_settings(ALERT_EMAIL=''), self.assertRaises(CommandError) as ctx:
            call_command('send_ops_alert', subject='x', body='y', stdout=StringIO(), stderr=StringIO())
        self.assertIn('ALERT_EMAIL', str(ctx.exception))

    def test_requires_body(self):
        with self.assertRaises(CommandError) as ctx:
            call_command('send_ops_alert', subject='x', body='   ', stdout=StringIO(), stderr=StringIO())
        self.assertIn('cuerpo', str(ctx.exception).lower())

    def test_requires_gmail(self):
        with override_settings(GMAIL_SENDER=''), self.assertRaises(CommandError) as ctx:
            call_command('send_ops_alert', subject='s', body='b', stdout=StringIO(), stderr=StringIO())
        self.assertIn('Gmail sin configurar', str(ctx.exception))

    @mock.patch.object(gmail.GmailSender, 'send', return_value='gm-1')
    def test_sends_to_all_recipients(self, send_mock):
        out = StringIO()
        call_command('send_ops_alert', subject='Alerta VPS', body='Algo falló', stdout=out, stderr=StringIO())
        self.assertEqual(send_mock.call_count, 2)
        send_mock.assert_any_call('ops@unal.edu.co', 'Alerta VPS', 'Algo falló')
        send_mock.assert_any_call('admin@unal.edu.co', 'Alerta VPS', 'Algo falló')
        self.assertIn('2 destinatario', out.getvalue())

    @mock.patch.object(gmail.GmailSender, 'send', return_value='gm-1')
    def test_reads_body_from_stdin(self, _send):
        import notifications.management.commands.send_ops_alert as cmd_module

        out = StringIO()
        with mock.patch.object(cmd_module.sys, 'stdin', StringIO('línea de aviso\n')), \
                mock.patch.object(cmd_module.sys.stdin, 'isatty', return_value=False):
            call_command('send_ops_alert', subject='Prueba', stdout=out, stderr=StringIO())
        self.assertEqual(_send.call_count, 2)
        _send.assert_any_call('ops@unal.edu.co', 'Prueba', 'línea de aviso\n')

    @mock.patch.object(gmail.GmailSender, 'send', side_effect=gmail.GmailAuthError('invalid_grant'))
    def test_auth_error_exits_with_error(self, _send):
        with self.assertRaises(CommandError) as ctx:
            call_command('send_ops_alert', subject='s', body='b', stdout=StringIO(), stderr=StringIO())
        self.assertIn('credenciales', str(ctx.exception).lower())