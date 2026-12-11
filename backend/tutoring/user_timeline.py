"""Línea de tiempo de una tutoría para quien participa en ella (segunda persona, es-CO).

Solo usa datos reales guardados; lo que no tenga fecha se omite salvo estados derivables sin inventar.
"""
from __future__ import annotations

from datetime import datetime

from django.db.models import Q
from django.utils import timezone

from accounts.models import Account
from notifications.models import InAppNotification, Notification
from payments.models import Payment
from reviews.models import Review

from .models import (Post, PostResponse, RescheduleProposal, SessionParticipant, TutoringSession,
                     WaitlistEntry)

PUBLICACION = 'PUBLICACION'
POSTULACION = 'POSTULACION'
PAGO = 'PAGO'
TUTORIA = 'TUTORIA'
CANCELACION = 'CANCELACION'
REPROGRAMACION = 'REPROGRAMACION'
RESENA = 'RESENA'
REEMBOLSO = 'REEMBOLSO'
AVISO = 'AVISO'

DAYS = ['lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado', 'domingo']
MONTHS = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre',
          'octubre', 'noviembre', 'diciembre']


def _clock(dt: datetime) -> str:
    dt = timezone.localtime(dt)
    return f"{(dt.hour % 12) or 12}:{dt.minute:02d} {'a. m.' if dt.hour < 12 else 'p. m.'}"


def _moment(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    d = timezone.localtime(dt)
    return f'el {DAYS[d.weekday()]} {d.day} de {MONTHS[d.month - 1]} a las {_clock(d)}'


def _first_name(account: Account | None, fallback: str = 'Alguien') -> str:
    if account is None:
        return fallback
    parts = (account.full_name or '').split()
    return parts[0] if parts else fallback


def _money(n: int) -> str:
    return f'$ {n:,}'.replace(',', '.')


def _finish_sentence(text: str) -> str:
    """Un solo punto final (las horas en es-CO ya traen «a. m.» / «p. m.»)."""
    text = text.rstrip()
    if text.endswith('..'):
        return text[:-1]
    if not text.endswith('.'):
        return f'{text}.'
    return text


def _add(events: list[dict], at: datetime | None, kind: str, text: str) -> None:
    if at is None:
        return
    events.append({'at': at.isoformat(), 'kind': kind, 'text': _finish_sentence(text)})


def _range_label(starts_at: datetime, ends_at: datetime, *, with_year: bool = True) -> str:
    s, e = timezone.localtime(starts_at), timezone.localtime(ends_at)
    mid = f' de {MONTHS[s.month - 1]}'
    if with_year:
        mid += f' de {s.year}'
    base = f'{DAYS[s.weekday()]} {s.day}{mid}, {_clock(s)} a {_clock(e)}'
    return base[0].upper() + base[1:]


def _schedule_label(post: Post) -> str:
    return _range_label(post.starts_at, post.ends_at, with_year=True)


def _tutor_line(participants: list[SessionParticipant], viewer_id: int) -> str:
    tutors = [p for p in participants if p.role == SessionParticipant.Role.TUTOR]
    if not tutors:
        return 'Sin tutor asignado'
    if len(tutors) == 1 and tutors[0].account_id == viewer_id:
        return 'Tú eres el tutor'
    names = ', '.join(_first_name(p.account) for p in tutors[:3])
    if len(tutors) > 3:
        names += f' y {len(tutors) - 3} más'
    return names


def _cancel_text(session: TutoringSession, post: Post, viewer: Account, participants: list[SessionParticipant]) -> str:
    when = _moment(session.cancelled_at) or 'en una fecha no registrada'
    actor = session.cancelled_by
    if actor is not None:
        if actor.pk == viewer.pk:
            return f'Cancelaste la tutoría {when}.'
        return f'{_first_name(actor)} canceló la tutoría {when}.'
    if post.status == Post.Status.CANCELLED and post.cancelled_at and post.cancelled_at == session.cancelled_at:
        if post.author_id == viewer.pk:
            return f'Retiraste la publicación {when} y se canceló la tutoría.'
        return f'{_first_name(post.author)} retiró la clase {when} y se canceló la tutoría.'
    return f'Se canceló la tutoría {when}.'


def _response_events(events: list[dict], post: Post, viewer: Account, participant_ids: set[int]) -> None:
    responses = list(
        PostResponse.objects.filter(post=post, responder_id__in=participant_ids).select_related('responder'))
    for r in responses:
        who = r.responder
        when = _moment(r.created_at)
        if who.pk == viewer.pk:
            if post.type == Post.Type.OFFER:
                text = f'Tomaste un cupo {when}.' if when else None
            elif post.target_tutor_id:
                text = f'Le pediste la tutoría a {_first_name(post.target_tutor)} {when}.' if when else None
            else:
                text = f'Te postulaste {when}.' if when else None
        else:
            if post.type == Post.Type.REQUEST and post.author_id == viewer.pk:
                text = f'{_first_name(who)} se postuló {when}.' if when else None
            else:
                text = None
        if text:
            _add(events, r.created_at, POSTULACION, text)

        if r.status == PostResponse.Status.ACCEPTED and r.responded_at:
            if who.pk == viewer.pk:
                _add(events, r.responded_at, POSTULACION,
                     f'{_first_name(post.author)} aceptó tu postulación {_moment(r.responded_at)}.')
            elif post.author_id == viewer.pk:
                _add(events, r.responded_at, POSTULACION,
                     f'Aceptaste la postulación de {_first_name(who)} {_moment(r.responded_at)}.')
        elif r.status in (PostResponse.Status.REJECTED,) and r.responded_at:
            if who.pk == viewer.pk:
                _add(events, r.responded_at, POSTULACION,
                     f'Tu postulación no fue elegida {_moment(r.responded_at)}.')
        elif r.status in (PostResponse.Status.WITHDRAWN, PostResponse.Status.RELEASED):
            at = r.responded_at or r.created_at
            if who.pk == viewer.pk:
                _add(events, at, POSTULACION, f'Entregaste tu cupo {_moment(at)}.')
            else:
                _add(events, at, POSTULACION, f'{_first_name(who)} entregó su cupo {_moment(at)}.')


def session_timeline(session: TutoringSession, viewer: Account) -> dict:
    """Eventos de una tutoría para `viewer`, ordenados cronológicamente."""
    post = session.post
    participants = list(session.participants.select_related('account'))
    if not any(p.account_id == viewer.pk for p in participants):
        raise ValueError('viewer is not a participant')

    participant_ids = {p.account_id for p in participants}
    events: list[dict] = []

    _add(events, session.created_at, TUTORIA, f'Se agendó la tutoría para {_schedule_label(post)}.')

    if post.target_tutor_id and post.type == Post.Type.REQUEST and post.published_at:
        if post.author_id == viewer.pk:
            _add(events, post.published_at, PUBLICACION,
                 f'Publicaste la solicitud para {_first_name(post.target_tutor)} {_moment(post.published_at)}.')
        elif post.target_tutor_id == viewer.pk and post.status == Post.Status.DECLINED:
            at = (PostResponse.objects.filter(post=post, responder_id=viewer.pk)
                  .values_list('responded_at', flat=True).first())
            if at:
                _add(events, at, CANCELACION, f'Rechazaste la solicitud {_moment(at)}.')

    _response_events(events, post, viewer, participant_ids)

    for e in WaitlistEntry.objects.filter(post=post, account=viewer):
        _add(events, e.created_at, POSTULACION, f'Entraste a la lista de espera {_moment(e.created_at)}.')
        if e.status == WaitlistEntry.Status.PROMOTED and e.resolved_at:
            _add(events, e.resolved_at, POSTULACION,
                 f'Obtuviste un cupo desde la lista de espera {_moment(e.resolved_at)}.')

    for p in Payment.objects.filter(
            Q(session=session) | Q(post=post, payer=viewer) | Q(response__post=post, payer=viewer)
    ).filter(payer=viewer).select_related('payer'):
        money = _money(p.amount)
        _add(events, p.created_at, PAGO, f'Iniciaste el pago de {money} {_moment(p.created_at)}.')
        if p.status == Payment.Status.APPROVED and p.paid_at:
            _add(events, p.paid_at, PAGO, f'Pagaste {money} {_moment(p.paid_at)}.')
        elif p.status in (Payment.Status.DECLINED, Payment.Status.ERROR, Payment.Status.VOIDED):
            _add(events, p.created_at, PAGO,
                 f'El pago de {money} no se aprobó ({p.get_status_display().lower()}).')
        if p.refund_status == Payment.Refund.REFUNDED and p.refunded_at:
            _add(events, p.refunded_at, REEMBOLSO, f'Recibiste el reembolso de {money} {_moment(p.refunded_at)}.')
        elif p.refund_status in (Payment.Refund.PENDING, Payment.Refund.PROCESSING) and (p.paid_at or p.created_at):
            at = p.paid_at or p.created_at
            _add(events, at, REEMBOLSO, f'Tu pago de {money} quedó por reembolsar.')

    for rp in RescheduleProposal.objects.filter(session=session).select_related('proposed_by'):
        who = rp.proposed_by
        slot = _range_label(rp.new_starts_at, rp.new_ends_at, with_year=False)
        when = _moment(rp.created_at)
        if who.pk == viewer.pk:
            _add(events, rp.created_at, REPROGRAMACION, f'Propusiste otro horario ({slot}) {when}.')
        else:
            _add(events, rp.created_at, REPROGRAMACION,
                 f'{_first_name(who)} propuso otro horario ({slot}) {when}.')
        if rp.status == RescheduleProposal.Status.ACCEPTED and rp.responded_at:
            _add(events, rp.responded_at, REPROGRAMACION,
                 f'Se aceptó el nuevo horario ({slot}) {_moment(rp.responded_at)}.')
        elif rp.status == RescheduleProposal.Status.REJECTED and rp.responded_at:
            _add(events, rp.responded_at, REPROGRAMACION,
                 f'Se rechazó el nuevo horario ({slot}) {_moment(rp.responded_at)}.')

    for p in participants:
        if p.confirmed_at:
            if p.account_id == viewer.pk:
                _add(events, p.confirmed_at, TUTORIA,
                     f'Confirmaste que la tutoría se realizó {_moment(p.confirmed_at)}.')
            else:
                _add(events, p.confirmed_at, TUTORIA,
                     f'{_first_name(p.account)} confirmó que la tutoría se realizó {_moment(p.confirmed_at)}.')

    if session.status == TutoringSession.Status.COMPLETED and session.completed_at:
        how = ('confirmada por las partes' if session.completion == TutoringSession.Completion.CONFIRMED
               else 'automáticamente al terminar la hora')
        _add(events, session.completed_at, TUTORIA,
             f'La tutoría se marcó como realizada ({how}) {_moment(session.completed_at)}.')

    if session.status == TutoringSession.Status.CANCELLED:
        at = session.cancelled_at
        if at:
            _add(events, at, CANCELACION, _cancel_text(session, post, viewer, participants))

    for r in Review.objects.filter(session=session, reviewer=viewer).select_related('tutor'):
        _add(events, r.created_at, RESENA,
             f'Dejaste una reseña de {r.rating} de 5 a {_first_name(r.tutor)} {_moment(r.created_at)}.')

    _inapp_avisos(events, session, viewer)
    _email_avisos(events, session, viewer)

    events.sort(key=lambda e: e['at'])
    deduped: list[dict] = []
    seen: set[tuple] = set()
    for e in events:
        key = (e['at'], e['kind'], e['text'])
        if key in seen:
            continue
        seen.add(key)
        deduped.append(e)

    return {
        'scheduled_label': _schedule_label(post),
        'subject_name': post.subject.name,
        'tutor_label': _tutor_line(participants, viewer.pk),
        'events': deduped,
    }


def _inapp_avisos(events: list[dict], session: TutoringSession, viewer: Account) -> None:
    post_id = session.post_id
    keys = (
        Q(dedupe_key=f'cancel:{session.pk}')
        | Q(dedupe_key__startswith=f'left:{session.pk}:')
        | Q(dedupe_key__startswith=f'resched:{session.pk}:')
        | Q(dedupe_key__startswith=f'wait:{post_id}:')
        | Q(dedupe_key=f'req-ok:{post_id}')
    )
    for row in InAppNotification.objects.filter(recipient=viewer).filter(keys):
        _add(events, row.created_at, AVISO, f'Recibiste un aviso en la app: {row.title}.')


def _email_avisos(events: list[dict], session: TutoringSession, viewer: Account) -> None:
    labels = {
        Notification.Kind.CONFIRMATION: 'Te enviamos el correo de confirmación',
        Notification.Kind.REMINDER_24H: 'Te enviamos un recordatorio 24 horas antes',
        Notification.Kind.REMINDER_1H: 'Te enviamos un recordatorio 1 hora antes',
        Notification.Kind.CANCELLED: 'Te enviamos el aviso de cancelación',
        Notification.Kind.RESCHEDULED: 'Te enviamos el aviso de nuevo horario',
    }
    for n in Notification.objects.filter(session=session, recipient=viewer, status=Notification.Status.SENT):
        at = n.sent_at or n.created_at
        label = labels.get(n.kind, 'Te enviamos un correo sobre esta tutoría')
        _add(events, at, AVISO, f'{label} {_moment(at)}.')


def timelines_for_sessions(sessions: list[TutoringSession], viewer: Account) -> dict[str, dict]:
    """Varias tutorías en consultas acotadas (participantes, post y materia)."""
    if not sessions:
        return {}
    session_ids = [s.pk for s in sessions]
    loaded = list(
        TutoringSession.objects.filter(pk__in=session_ids)
        .select_related('post__subject', 'post__author', 'post__target_tutor', 'cancelled_by')
        .prefetch_related('participants__account'))
    by_id = {s.pk: s for s in loaded}
    out: dict[str, dict] = {}
    for sid in session_ids:
        s = by_id.get(sid)
        if s is None:
            continue
        out[str(sid)] = session_timeline(s, viewer)
    return out