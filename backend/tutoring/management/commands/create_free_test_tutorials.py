"""Crea ofertas de tutoría gratuitas (precio 0) para pruebas en producción u otros entornos.

Ejemplo (12 de diciembre de 2026, 16:00 hora de Bogotá, duración 2 horas):

  python manage.py create_free_test_tutorials \\
    --starts-at "2026-12-12T16:00:00-05:00"

También puedes pasar fecha y hora por separado (zona por defecto: America/Bogota):

  python manage.py create_free_test_tutorials --date 2026-12-12 --time 16:00 --duration-minutes 120
"""
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from catalog.models import Subject
from tutoring import services
from tutoring.models import Post

BOGOTA = ZoneInfo('America/Bogota')


class Command(BaseCommand):
    help = 'Publica una o más ofertas gratuitas de prueba (precio 0) con fecha y hora configurables.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--starts-at',
            help='Inicio en ISO 8601 con zona horaria (p. ej. 2026-12-12T16:00:00-05:00).',
        )
        parser.add_argument('--date', help='Fecha de inicio (yyyy-mm-dd) en America/Bogota si no usas --starts-at.')
        parser.add_argument('--time', default='16:00', help='Hora de inicio HH:MM en America/Bogota (por defecto 16:00).')
        parser.add_argument('--duration-minutes', type=int, default=120, help='Duración en minutos (por defecto 120).')
        parser.add_argument('--capacity', type=int, default=8, help='Cupo de la oferta (por defecto 8).')
        parser.add_argument('--count', type=int, default=1, help='Cuántas ofertas crear (cada una 1 h después de la anterior).')
        parser.add_argument('--tutor-email', required=True, help='Correo @unal.edu.co del tutor que publica (debe ser tutor activo).')
        parser.add_argument('--subject', default='Cálculo diferencial', help='Nombre exacto de la materia en catálogo.')
        parser.add_argument('--title', default='Tutoría gratuita de prueba (Ingesoft 2)', help='Título de la publicación.')
        parser.add_argument('--modality', choices=('VIRTUAL', 'IN_PERSON'), default='VIRTUAL')
        parser.add_argument('--place', default='', help='Lugar si la modalidad es presencial.')

    def handle(self, *args, **options):
        from accounts.models import Account

        tutor = Account.objects.filter(email__iexact=options['tutor_email']).first()
        if tutor is None or not tutor.is_active_tutor:
            raise CommandError('El tutor no existe o no tiene perfil de tutor activo y aprobado.')

        subject = Subject.objects.filter(name=options['subject']).first()
        if subject is None:
            raise CommandError(f'No hay materia con nombre «{options["subject"]}». Carga el catálogo primero.')

        starts = self._parse_start(options)
        duration = timedelta(minutes=options['duration_minutes'])
        created: list[Post] = []

        with transaction.atomic():
            for i in range(options['count']):
                slot_start = starts + timedelta(hours=i)
                slot_end = slot_start + duration
                post = services.create_post(tutor, {
                    'type': Post.Type.OFFER,
                    'subject': subject,
                    'title': options['title'] if options['count'] == 1 else f'{options["title"]} ({i + 1})',
                    'description': 'Sesión de prueba gratuita creada con create_free_test_tutorials.',
                    'modality': options['modality'],
                    'place': options['place'] if options['modality'] == 'IN_PERSON' else '',
                    'price': 0,
                    'capacity': options['capacity'],
                    'starts_at': slot_start,
                    'ends_at': slot_end,
                })
                created.append(post)

        for post in created:
            self.stdout.write(self.style.SUCCESS(
                f'Oferta gratuita #{post.pk}: {post.title} — {post.starts_at.isoformat()} → {post.ends_at.isoformat()}'))

    def _parse_start(self, options) -> datetime:
        if options.get('starts_at'):
            try:
                dt = datetime.fromisoformat(options['starts_at'])
            except ValueError as exc:
                raise CommandError('--starts-at no es una fecha ISO válida.') from exc
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=BOGOTA)
            return dt
        if not options.get('date'):
            raise CommandError('Indica --starts-at o --date (y opcionalmente --time).')
        try:
            day = date.fromisoformat(options['date'])
            hh, mm = options['time'].split(':')[:2]
            clock = time(int(hh), int(mm))
        except (ValueError, TypeError) as exc:
            raise CommandError('Revisa --date (yyyy-mm-dd) y --time (HH:MM).') from exc
        return datetime.combine(day, clock, BOGOTA)