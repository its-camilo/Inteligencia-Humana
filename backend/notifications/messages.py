"""Texto de cada correo. Español, texto plano, sin datos de contacto de la otra persona."""
from datetime import datetime

from django.conf import settings
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from tutoring.models import SessionParticipant

from . import email_brand, email_render
from .models import Notification

K = Notification.Kind
DAYS = ['lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado', 'domingo']
MONTHS = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre',
          'noviembre', 'diciembre']
MAX_NAMES = 5

_TONE_BY_KIND = {
    K.CONFIRMATION: 'scheduled',
    K.REMINDER_24H: 'reminder',
    K.REMINDER_1H: 'reminder',
    K.CANCELLED: 'cancelled',
    K.RESCHEDULED: 'rescheduled',
    K.SEAT_LEFT: 'rescheduled',
}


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


def _detail_rows(n: Notification, starts_at: datetime) -> list[tuple[str, str]]:
    post = n.session.post
    participants = list(n.session.participants.select_related('account'))
    mine = next((p for p in participants if p.account_id == n.recipient_id), None)
    other_role = (SessionParticipant.Role.LEARNER if mine and mine.role == SessionParticipant.Role.TUTOR
                  else SessionParticipant.Role.TUTOR)
    others = [p.account for p in participants if p.role == other_role and p.account_id != n.recipient_id]
    rows = [('Tutoría', post.title), ('Materia', post.subject.name), ('Cuándo', when(starts_at, post.ends_at))]
    if n.kind == K.CONFIRMATION:  # la confirmación de inscripción dice cuánto cuesta el cupo
        rows.append(('Precio', price_text(post.price)))
    if mine:
        rows.append(('Tu rol', 'tutor' if mine.role == SessionParticipant.Role.TUTOR else 'aprendiz'))
    if others:
        rows.append(('Con', _names(others)))
    if post.modality == post.Modality.IN_PERSON:
        rows.append(('Lugar', n.session.place_or_link or post.place))
    else:
        rows.append(('Modalidad', 'virtual'))
    return rows


def _details(n: Notification, starts_at: datetime) -> list[str]:
    return [f'{label}: {value}' for label, value in _detail_rows(n, starts_at)]


def price_text(pesos: int) -> str:
    """'gratuita' o el precio en pesos colombianos, p. ej. '$20.000 COP'."""
    return 'gratuita' if not pesos else f'${pesos:,} COP'.replace(',', '.')


def _footer() -> list[str]:
    link = f'{settings.APP_URL}/mis-tutorias' if settings.APP_URL else ''
    return ([f'Ver mis tutorías: {link}', ''] if link else ['']) + [
        'Este mensaje es automático, no respondas a este correo.', 'Inteligencia Humana · Universidad Nacional de Colombia']


def _head(kind: str, payload: dict) -> tuple[str, str]:
    if kind == K.SEAT_LEFT:  # quien entregó y el tutor reciben el mismo tipo con textos distintos
        if payload.get('for') == 'learner':
            return ('Entregaste tu cupo', 'Tu cupo quedó entregado. Ya no estás en esta tutoría.')
        return ('Un aprendiz entregó su cupo', 'La tutoría sigue para los demás aprendices.')
    return {
        K.CONFIRMATION: ('Tutoría agendada', 'Tu tutoría quedó agendada.'),
        K.REMINDER_24H: ('Tu tutoría es en 24 horas', 'Te recordamos que tu tutoría es mañana.'),
        K.REMINDER_1H: ('Tu tutoría empieza en 1 hora', 'Te recordamos que tu tutoría empieza en una hora.'),
        K.CANCELLED: ('Tutoría cancelada', 'Esta tutoría se canceló y ya no está en tu agenda.'),
        K.RESCHEDULED: ('Nuevo horario de tu tutoría', 'Tú y la otra persona acordaron un nuevo horario.'),
    }[kind]


def _html_extra_lines(n: Notification) -> list[str]:
    post = n.session.post
    extra: list[str] = []
    if n.kind == K.RESCHEDULED and n.payload.get('old_starts_at'):
        old_start = parse_datetime(n.payload['old_starts_at'])
        old_end = parse_datetime(n.payload.get('old_ends_at') or '')
        if old_start:
            extra.append(f'Horario anterior: {when(old_start, old_end)}')
    if n.kind == K.CANCELLED and post.price > 0:
        extra.append('Si ya habías pagado, la administración revisará la devolución.')
    if n.kind == K.SEAT_LEFT and post.price > 0 and n.payload.get('for') == 'learner':
        extra.append('Si ya pagaste, la administración revisará la devolución; no es automática.')
    return extra


def _html_body(n: Notification, hello: str, head: tuple[str, str], start) -> str:
    post = n.session.post
    rows = [{'label': label, 'value': value} for label, value in _detail_rows(n, start)]
    extra = _html_extra_lines(n)
    cta = f'{settings.APP_URL.rstrip("/")}/mis-tutorias' if settings.APP_URL else ''
    return email_render.render_transactional(
        greeting=hello,
        headline_title=head[0],
        headline_lead=head[1],
        tone=_TONE_BY_KIND[n.kind],
        rows=rows,
        extra_paragraphs=extra,
        preheader=f'{head[0]} — {post.title}',
        cta_url=cta,
    )


def render(n: Notification) -> tuple[str, str, str]:
    """Asunto, cuerpo en texto plano y cuerpo HTML."""
    post = n.session.post
    hello = f'Hola {_first_name(n.recipient.full_name, n.to_email)},'
    start = n.starts_at
    head = _head(n.kind, n.payload)
    lines = [hello, '', head[1], '', *_details(n, start), *_html_extra_lines(n)]
    text = '\n'.join(lines + [''] + _footer())
    html = _html_body(n, hello, head, start)
    return f'{head[0]}: {post.title}', text, html