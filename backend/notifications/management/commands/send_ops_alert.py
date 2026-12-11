"""python manage.py send_ops_alert — correo de operaciones (monitoreo del VPS, avisos internos).

El monitor del host lo invoca con `docker compose run --rm --no-deps api`. Destinatarios en
`ALERT_EMAIL` (lista separada por comas en .env.prod).

  manage.py send_ops_alert --subject "..." --body "..."
  echo "cuerpo" | manage.py send_ops_alert --subject "..."
"""
import sys

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from notifications import gmail


def parse_recipients(raw: str) -> list[str]:
    return [part.strip() for part in raw.split(',') if part.strip()]


class Command(BaseCommand):
    help = 'Envía un correo de operaciones a ALERT_EMAIL por Gmail (monitoreo del VPS).'

    def add_arguments(self, parser):
        parser.add_argument('--subject', required=True, help='Asunto del correo.')
        parser.add_argument('--body', default='', help='Cuerpo en texto plano; si falta, se lee de stdin.')

    def handle(self, *args, **options):
        recipients = parse_recipients(getattr(settings, 'ALERT_EMAIL', ''))
        if not recipients:
            raise CommandError(
                'ALERT_EMAIL no está definido o está vacío. Agrega destinatarios en .env.prod '
                '(separados por comas).')

        body = options['body']
        if not body and not sys.stdin.isatty():
            body = sys.stdin.read()
        if not body.strip():
            raise CommandError('Falta el cuerpo del correo: usa --body o envíalo por stdin.')

        if not gmail.is_configured():
            missing = ', '.join(gmail.missing_settings())
            raise CommandError(f'Gmail sin configurar (faltan: {missing}). No se envió el aviso.')

        subject = options['subject'].strip()
        if not subject:
            raise CommandError('El asunto no puede estar vacío.')

        sender = gmail.GmailSender()
        sent = 0
        errors: list[str] = []
        for address in recipients:
            try:
                sender.send(address, subject, body)
                sent += 1
            except gmail.GmailAuthError as e:
                raise CommandError(f'Gmail rechazó las credenciales: {e}') from e
            except gmail.GmailError as e:
                errors.append(f'{address}: {e}')

        if errors and sent == 0:
            raise CommandError('; '.join(errors))
        if errors:
            self.stderr.write(self.style.WARNING('Algunos destinatarios fallaron: ' + '; '.join(errors)))
        self.stdout.write(self.style.SUCCESS(f'Aviso enviado a {sent} destinatario(s).'))