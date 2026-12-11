"""python manage.py send_due_notifications — envía los correos de tutorías que ya vencieron.

Pensado para cron o un systemd timer cada 5 a 10 minutos (ver docs/NOTIFICACIONES.md). Cada corrida:
0. crea los recordatorios dentro de la app (centro de notificaciones),
1. pone recordatorios a tutorías ya agendadas que no los tengan,
2. envía por Gmail lo que ya venció, con reintentos escalonados y sin repetir lo ya enviado.

Sin credenciales de Gmail termina bien y deja todo en cola. Con credenciales rechazadas por Google
termina con error (código 1) para que el programador de tareas lo marque como fallido.
"""
from django.core.management.base import BaseCommand, CommandError

from config.locks import release_management_lock, try_management_lock
from notifications import gmail, inbox, services


class Command(BaseCommand):
    help = 'Envía por Gmail los correos de tutorías vencidos en la cola.'

    def add_arguments(self, parser):
        parser.add_argument('--limit', type=int, default=200, help='Máximo de correos por corrida (por defecto 200).')

    def handle(self, *args, **options):
        if not try_management_lock('send_due_notifications'):
            self.stdout.write('Otra corrida de send_due_notifications sigue en curso; se omite.')
            return
        try:
            reminders = inbox.send_due_reminders()  # avisos dentro de la app: no dependen de Gmail
            self.stdout.write(f'Recordatorios dentro de la app: {reminders}.')
            backfilled = services.backfill_reminders()
            report = services.deliver_due(limit=options['limit'])
            if not report.configured:
                self.stdout.write(self.style.WARNING(
                    f'Gmail sin configurar (faltan: {", ".join(gmail.missing_settings())}). '
                    f'Quedan en cola {report.waiting} correos vencidos; no se envió ninguno.'))
                return
            self.stdout.write(self.style.SUCCESS(
                f'Enviados: {report.sent}. Descartados: {report.skipped}. A reintentar: {report.retry}. '
                f'Fallidos: {report.failed}. Recordatorios nuevos: {backfilled}.'))
            for line in report.errors[:10]:
                self.stderr.write(f'  error {line}')
            if report.auth_error:
                raise CommandError(f'Gmail rechazó las credenciales: {report.auth_error}')
        finally:
            release_management_lock('send_due_notifications')
