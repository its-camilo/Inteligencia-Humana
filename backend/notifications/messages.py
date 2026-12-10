"""Texto de cada correo. Español, texto plano, sin datos de contacto de la otra persona."""
from datetime import datetime

from django.conf import settings
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from tutoring.models import SessionParticipant

from .models import Notification

K = Notification.Kind
DAYS = ['lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado', 'domingo']
MONTHS = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre',
          'noviembre', 'diciembre']
MAX_NAMES = 5


def _clock(dt: datetime) -> str:
    dt = timezone.localtime(dt)
    return f"{(dt.hour % 12) or 12}:{dt.minute:02d} {'a. m.' if dt.hour < 12 else 'p. m.'}"


def when(starts_at: datetime, ends_at: datetime | None = None) -> str:
    """"lunes 14 de diciembre de 2026, 3:00 p. m. a 4:00 p. m." en hora de Colombia."""
    s = timezone.localtime(starts_at)
    text = f'{DAYS[s.weekday()]} {s.day} de {MONTHS[s.month - 1]} de {s.year}, {_clock(s)}'
    return f'{text} a {_clock(ends_at)}' if ends_at else text


def _first_name(full_name: str, fallback: str) -> str:
    return full_name.split()[0] if full_name.split() else fallback


def _names(people) -> str:
    names = [p.full_name or p.email for p in people]
    shown = ', '.join(names[:MAX_NAMES])
    return shown + (f' y {len(names) - MAX_NAMES} más' if len(names) > MAX_NAMES else '')


def _details(n: Notification, starts_at: datetime) -> list[str]:
    post = n.session.post
    participants = list(n.session.participants.select_related('account'))
    mine = next((p for p in participants if p.account_id == n.recipient_id), None)
    # El tutor ve a sus aprendices. Cada aprendiz ve solo al tutor, no a los demás aprendices.
    other_role = (SessionParticipant.Role.LEARNER if mine and mine.role == SessionParticipant.Role.TUTOR
                  else SessionParticipant.Role.TUTOR)
    others = [p.account for p in participants if p.role == other_role and p.account_id != n.recipient_id]
    lines = [f'Tutoría: {post.title}', f'Materia: {post.subject.name}', f'Cuándo: {when(starts_at, post.ends_at)}']
    if mine:
        lines.append('Tu rol: ' + ('tutor' if mine.role == SessionParticipant.Role.TUTOR else 'aprendiz'))
    if others:
        lines.append(f'Con: {_names(others)}')
    if post.modality == post.Modality.IN_PERSON:
        lines.append(f'Lugar: {n.session.place_or_link or post.place}')
    else:
        lines.append('Modalidad: virtual')
    return lines


def _footer() -> list[str]:
    link = f'{settings.APP_URL}/mis-tutorias' if settings.APP_URL else ''
    return ([f'Ver mis tutorías: {link}', ''] if link else ['']) + [
        'Este mensaje es automático, no respondas a este correo.', 'Inteligencia Humana · Universidad Nacional de Colombia']


def render(n: Notification) -> tuple[str, str]:
    """Asunto y cuerpo del correo, con los datos de la tutoría tal como están ahora."""
    post = n.session.post
    hello = f'Hola {_first_name(n.recipient.full_name, n.to_email)},'
    start = n.starts_at
    head = {
        K.CONFIRMATION: ('Tutoría agendada', 'Tu tutoría quedó agendada.'),
        K.REMINDER_24H: ('Tu tutoría es en 24 horas', 'Te recordamos que tu tutoría es mañana.'),
        K.REMINDER_1H: ('Tu tutoría empieza en 1 hora', 'Te recordamos que tu tutoría empieza en una hora.'),
        K.CANCELLED: ('Tutoría cancelada', 'Esta tutoría se canceló y ya no está en tu agenda.'),
        K.RESCHEDULED: ('Nuevo horario de tu tutoría', 'Tú y la otra persona acordaron un nuevo horario.'),
    }[n.kind]
    lines = [hello, '', head[1], '', *_details(n, start)]
    if n.kind == K.RESCHEDULED and n.payload.get('old_starts_at'):
        old_start = parse_datetime(n.payload['old_starts_at'])
        old_end = parse_datetime(n.payload.get('old_ends_at') or '')
        if old_start:
            lines.append(f'Horario anterior: {when(old_start, old_end)}')
    if n.kind == K.CANCELLED and post.price > 0:
        lines.append('Si ya habías pagado, la administración revisará la devolución.')
    return f'{head[0]}: {post.title}', '\n'.join(lines + [''] + _footer())
