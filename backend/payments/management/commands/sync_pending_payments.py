"""python manage.py sync_pending_payments — confirma con Wompi los pagos que siguen pendientes.

Cubre el caso en que el webhook se perdió o tardó (p. ej. un PSE que termina minutos después).
Un pago pendiente no ocupa cupo: el cupo se confirma solo cuando Wompi aprueba el pago.
Pensado para un programador de tareas (cron, systemd timer o Render Cron Job) cada 5 a 10 minutos.
Es idempotente: un pago ya resuelto no se toca. Sin llaves de Wompi no hace nada.
"""
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from config.locks import release_management_lock, try_management_lock
from payments import services, wompi
from payments.models import Payment


class Command(BaseCommand):
    help = 'Consulta a Wompi los pagos pendientes y aplica su resultado.'

    def add_arguments(self, parser):
        parser.add_argument('--min-age', type=int, default=2,
                            help='Minutos que debe llevar creado un pago antes de consultarlo (por defecto 2).')
        parser.add_argument('--max-age-hours', type=int, default=72,
                            help='No consultar pagos más viejos que esto (por defecto 72).')

    def handle(self, *args, **options):
        if not try_management_lock('sync_pending_payments'):
            self.stdout.write('Otra corrida de sync_pending_payments sigue en curso; se omite.')
            return
        try:
            issues = wompi.configuration_issues()
            if issues:
                self.stdout.write(self.style.WARNING('Wompi sin configurar, nada que sincronizar: ' + '; '.join(issues)))
                return
            now = timezone.now()
            pending = Payment.objects.filter(
                status=Payment.Status.PENDING,
                created_at__lte=now - timedelta(minutes=options['min_age']),
                created_at__gte=now - timedelta(hours=options['max_age_hours']))
            total = pending.count()
            changed = services.sync_pending(pending)
            self.stdout.write(self.style.SUCCESS(f'Pagos pendientes revisados: {total}. Resueltos: {changed}.'))
        finally:
            release_management_lock('sync_pending_payments')
