"""Línea de tiempo de una publicación: todo lo que le pasó, ordenado por fecha. Solo para la administración local.

Se arma desde las tablas que ya guardan fechas (publicación, postulaciones, pagos, tutorías, reprogramaciones,
listas de espera, reseñas, solicitudes de pago al tutor) y desde el registro de auditoría de los reembolsos,
las reseñas ocultas y los pagos a tutores. Lo que no tiene fecha guardada se muestra como estado actual y no se inventa.
"""
from django.db.models import Q

from accounts.models import AdminAuditLog
from payments.models import Payment, PayoutRequest
from reviews.models import Review

from .models import Post, PostResponse, RescheduleProposal, SessionParticipant, TutoringSession, WaitlistEntry

# Categorías para filtrar y pintar la línea de tiempo en el admin.
PUBLICACION = 'PUBLICACION'
POSTULACION = 'POSTULACION'
PAGO = 'PAGO'
TUTORIA = 'TUTORIA'
CANCELACION = 'CANCELACION'
REPROGRAMACION = 'REPROGRAMACION'
RESENA = 'RESENA'
REEMBOLSO = 'REEMBOLSO'
PAGO_TUTOR = 'PAGO_TUTOR'
ADMIN = 'ADMIN'


def _event(at, kind: str, label: str, detail: str = '', actor: str = '') -> dict:
    return {'at': at.isoformat() if at else None, 'kind': kind, 'label': label, 'detail': detail, 'actor': actor}


def _name(account) -> str:
    return account.full_name if account else ''


def post_timeline(post: Post) -> dict:
    """Eventos de una publicación con sus postulaciones, tutorías, pagos y demás."""
    events: list[dict] = []
    responses = list(post.responses.select_related('responder'))
    sessions = list(post.sessions.prefetch_related('participants__account', 'reschedules__proposed_by'))
    session_ids = [s.pk for s in sessions]

    events.append(_event(post.published_at, PUBLICACION,
                         'Publicación creada', f'{post.get_type_display()}: {post.title}', _name(post.author)))
    if post.status == Post.Status.CANCELLED:
        events.append(_event(post.cancelled_at, CANCELACION, 'Publicación retirada por su autor',
                             'No se cancela una tutoría ya realizada.', _name(post.author)))
    elif post.status == Post.Status.DECLINED:
        events.append(_event(None, CANCELACION, 'El tutor rechazó la solicitud directa', 'Estado actual.'))

    for r in responses:
        who = _name(r.responder)
        if post.type == Post.Type.OFFER:
            events.append(_event(r.created_at, POSTULACION, 'Tomó un cupo', who, who))
        else:
            events.append(_event(r.created_at, POSTULACION, 'Se postuló a la solicitud', who, who))
        if r.status == PostResponse.Status.ACCEPTED and r.responded_at:
            events.append(_event(r.responded_at, POSTULACION, 'Postulación aceptada', who, _name(post.author)))
        elif r.status == PostResponse.Status.REJECTED and r.responded_at:
            events.append(_event(r.responded_at, POSTULACION, 'Postulación no elegida', who))
        elif r.status == PostResponse.Status.WITHDRAWN:
            events.append(_event(None, POSTULACION, 'Postulación retirada', 'Sin fecha guardada.', who))

    for e in WaitlistEntry.objects.filter(post=post).select_related('account'):
        who = _name(e.account)
        events.append(_event(e.created_at, POSTULACION, 'Entró a la lista de espera', who, who))
        if e.status == WaitlistEntry.Status.PROMOTED:
            events.append(_event(e.resolved_at, POSTULACION, 'Obtuvo un cupo desde la lista de espera', who))

    payments = list(Payment.objects.filter(
        Q(post=post) | Q(response__post=post) | Q(session_id__in=session_ids)).select_related('payer').distinct())
    reviews = list(Review.objects.filter(session_id__in=session_ids).select_related('reviewer', 'tutor', 'moderated_by'))
    payouts = list(PayoutRequest.objects.filter(session_id__in=session_ids).select_related('tutor', 'reviewed_by', 'sent_by'))
    # Quién y cuándo: si el registro de auditoría tiene la acción, ese evento es la fuente (no se duplica).
    audited, audited_rows = _audited(payments, reviews, payouts)

    for p in payments:
        who = _name(p.payer)
        money = f'${p.amount:,} COP'.replace(',', '.')
        events.append(_event(p.created_at, PAGO, 'Intento de pago en Wompi', f'{money} · referencia {p.reference}', who))
        if p.status == Payment.Status.APPROVED and p.paid_at:
            events.append(_event(p.paid_at, PAGO, 'Pago aprobado', money, who))
        elif p.status in (Payment.Status.DECLINED, Payment.Status.ERROR, Payment.Status.VOIDED):
            events.append(_event(None, PAGO, f'Pago {p.get_status_display().lower()}', money, who))
        if p.refund_status == Payment.Refund.REFUNDED and p.refunded_at and ('payment', str(p.pk)) not in audited:
            events.append(_event(p.refunded_at, REEMBOLSO, 'Reembolso hecho', money, who))
        elif p.refund_status in (Payment.Refund.PENDING, Payment.Refund.PROCESSING):
            # No se guarda cuándo quedó por reembolsar: se usa la fecha del pago y el detalle lo dice.
            events.append(_event(p.paid_at or p.created_at, REEMBOLSO,
                                 'Por reembolsar (estado actual)', money, who))

    for s in sessions:
        events.extend(_session_events(s))

    for r in reviews:
        who = _name(r.reviewer)
        events.append(_event(r.created_at, RESENA, f'Reseña de {r.rating} de 5', f'a {_name(r.tutor)}', who))
        if r.status == Review.Status.HIDDEN and ('review', str(r.pk)) not in audited:
            events.append(_event(r.moderated_at, ADMIN, 'Reseña oculta (estado actual)', r.moderation_reason))

    for po in payouts:
        who = _name(po.tutor)
        money = f'${po.amount:,} COP'.replace(',', '.')
        events.append(_event(po.created_at, PAGO_TUTOR, 'El tutor pidió el pago de la tutoría', money, who))
        if po.reviewed_at and ('payout', str(po.pk)) not in audited:
            verdict = 'Pago a tutor rechazado' if po.status == PayoutRequest.Status.REJECTED else 'Pago a tutor aprobado'
            events.append(_event(po.reviewed_at, PAGO_TUTOR, verdict, po.rejection_reason, _name(po.reviewed_by)))
        if po.status == PayoutRequest.Status.SENT and ('payout', str(po.pk)) not in audited:
            events.append(_event(None, PAGO_TUTOR, 'Transferencia enviada al tutor',
                                 f'Fecha {po.sent_on:%d/%m/%Y}. Referencia {po.transfer_reference or "—"}.',
                                 _name(po.sent_by)))

    events.extend(_audit_events(audited_rows))
    events.sort(key=lambda e: (e['at'] is None, e['at'] or ''))
    return {
        'post': {
            'id': str(post.pk), 'title': post.title, 'type': post.type, 'status': post.status,
            'author': _name(post.author), 'subject': post.subject.name, 'price': post.price,
            'capacity': post.capacity, 'starts_at': post.starts_at.isoformat(),
        },
        'sessions': [{'id': str(s.pk), 'status': s.status} for s in sessions],
        'events': events,
    }


def _session_events(s: TutoringSession) -> list[dict]:
    out = [_event(s.created_at, TUTORIA, 'Tutoría agendada',
                  ', '.join(f'{_name(p.account)} ({p.get_role_display().lower()})' for p in s.participants.all()))]
    for p in s.participants.all():
        if p.confirmed_at:
            out.append(_event(p.confirmed_at, TUTORIA, 'Confirmó que la tutoría se realizó', '', _name(p.account)))
    if s.status == TutoringSession.Status.COMPLETED and s.completed_at:
        how = 'confirmada por las partes' if s.completion == TutoringSession.Completion.CONFIRMED else 'automática al terminar la hora'
        out.append(_event(s.completed_at, TUTORIA, 'Tutoría realizada', how))
    if s.status == TutoringSession.Status.CANCELLED:
        out.append(_event(s.cancelled_at, CANCELACION, 'Tutoría cancelada',
                          'Sin fecha guardada: se canceló antes de registrar fechas.' if s.cancelled_at is None else ''))
    for rp in s.reschedules.all():
        who = _name(rp.proposed_by)
        when = f'{rp.new_starts_at:%d/%m/%Y %H:%M} a {rp.new_ends_at:%H:%M}'
        out.append(_event(rp.created_at, REPROGRAMACION, 'Propuso un nuevo horario', when, who))
        if rp.status == RescheduleProposal.Status.ACCEPTED:
            out.append(_event(rp.responded_at, REPROGRAMACION, 'Nuevo horario aceptado', when))
        elif rp.status == RescheduleProposal.Status.REJECTED:
            out.append(_event(rp.responded_at, REPROGRAMACION, 'Nuevo horario rechazado', when))
        elif rp.status == RescheduleProposal.Status.CANCELLED:
            out.append(_event(None, REPROGRAMACION, 'Propuesta de horario retirada', when, who))
    return out


AUDITED_TARGETS = ('payment', 'review', 'payout')


def _audited(payments, reviews, payouts):
    """Acciones de administración sobre esta publicación. Devuelve ({(objetivo, id)}, filas de auditoría)."""
    ids = {'payment': [p.pk for p in payments], 'review': [r.pk for r in reviews], 'payout': [po.pk for po in payouts]}
    q = Q()
    for kind in AUDITED_TARGETS:
        if ids[kind]:
            q |= Q(target_type=kind, target_id__in=[str(i) for i in ids[kind]])
    rows = list(AdminAuditLog.objects.filter(q).order_by('created_at', 'id')) if q else []
    return {(row.target_type, row.target_id) for row in rows}, rows


def _audit_events(rows) -> list[dict]:
    return [_event(row.created_at, ADMIN, row.get_action_display(), row.detail or row.target_label, row.actor_label)
            for row in rows]
