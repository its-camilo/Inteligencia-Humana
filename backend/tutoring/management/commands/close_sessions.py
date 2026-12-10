"""python manage.py close_sessions — pasa a "realizada" las tutorías cuya hora de fin ya pasó.

La agenda ya lo hace sola al abrirse. Este comando sirve para un programador de tareas (cron,
Render Cron Job) y así el historial y la reputación estén al día aunque nadie entre.
"""
from django.core.management.base import BaseCommand

from tutoring import lifecycle


class Command(BaseCommand):
    help = 'Cierra las tutorías programadas que ya terminaron.'

    def handle(self, *args, **options):
        closed = lifecycle.complete_due_sessions()
        self.stdout.write(self.style.SUCCESS(f'Tutorías cerradas: {closed}.'))
