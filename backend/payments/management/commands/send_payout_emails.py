"""python manage.py send_payout_emails — envía los correos de pagos a tutores y pasa a revisión lo que ya tiene opiniones.

Programarlo cada 5 minutos junto con send_due_notifications (ver docs/NOTIFICACIONES.md).
"""
from django.core.management.base import BaseCommand

from config.locks import release_management_lock, try_management_lock
from payments import payout_outbox, payouts


class Command(BaseCommand):
    help = 'Envía los correos de solicitudes de pago en cola y revisa las que ya tienen todas las opiniones.'

    def handle(self, *args, **options):
        if not try_management_lock('send_payout_emails'):
            self.stdout.write('Otra corrida de send_payout_emails sigue en curso; se omite.')
            return
        try:
            moved = payouts.advance_all()
            report = payout_outbox.deliver_due()
            self.stdout.write(f'Solicitudes pasadas a revisión: {moved}.')
            if not report['configured']:
                self.stdout.write(f'Gmail sin configurar: {report["waiting"]} correo(s) de pago siguen en cola.')
                return
            self.stdout.write(f'Correos enviados: {report["sent"]}. Reintentarán: {report["retry"]}. Fallidos: {report["failed"]}.')
        finally:
            release_management_lock('send_payout_emails')
