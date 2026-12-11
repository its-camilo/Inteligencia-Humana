"""Métricas para la administración: usuarios, tutorías, cobros y cancelaciones.

Por defecto cuenta solo datos reales: deja fuera las cuentas demo (`demo.*`, ver synthetic.py) y las tutorías
donde participa una, y a los administradores locales. `include_demo=True` las suma.

Filtros: rango de fechas (día de la tutoría), materia, tutor (quien enseña) y estado de la tutoría.
Materia, tutor y estado acotan las tutorías y, con ellas, sus cobros y cancelaciones. Los usuarios no se filtran.
"""
from datetime import date, datetime, time

from django.db.models import Count, Q, Sum
from django.db.models.functions import TruncDate
from django.utils import timezone

from accounts.models import Account, TutorProfile
from catalog.models import Subject
from payments.models import Payment

from . import lifecycle
from .models import Post, SessionParticipant, TutoringSession
from .synthetic import DEMO_EMAIL_PREFIX

S = TutoringSession.Status


def _day_bounds(start: date | None, end: date | None):
    tz = timezone.get_current_timezone()
    return (datetime.combine(start, time.min, tz) if start else None,
            datetime.combine(end, time.max, tz) if end else None)


def _pesos(cents) -> int:
    return int(cents or 0) // 100


def _sessions_by_status(qs) -> dict:
    row = qs.aggregate(
        total=Count('id'),
        scheduled=Count('id', filter=Q(status=S.SCHEDULED)),
        completed=Count('id', filter=Q(status=S.COMPLETED)),
        cancelled=Count('id', filter=Q(status=S.CANCELLED)),
    )
    row['cancellation_rate'] = round(row['cancelled'] / row['total'], 3) if row['total'] else 0.0
    return row


def _money(qs_payments) -> dict:
    """Cobros de las tutorías del filtro: lo cobrado vigente, lo devuelto y lo que falta por devolver (en pesos)."""
    row = qs_payments.aggregate(
        gross=Sum('amount_in_cents', filter=Q(status=Payment.Status.APPROVED, refund_status=Payment.Refund.NONE)),
        paid_seats=Count('id', filter=Q(status=Payment.Status.APPROVED, refund_status=Payment.Refund.NONE)),
        refunded=Sum('amount_in_cents', filter=Q(refund_status=Payment.Refund.REFUNDED)),
        refund_pending=Sum('amount_in_cents', filter=Q(refund_status__in=[Payment.Refund.PENDING,
                                                                          Payment.Refund.PROCESSING])),
    )
    gross = _pesos(row['gross'])
    seats = row['paid_seats'] or 0
    return {
        'collected': gross,
        'paid_seats': seats,
        'average_ticket': round(gross / seats) if seats else 0,
        'refunded': _pesos(row['refunded']),
        'refund_pending': _pesos(row['refund_pending']),
    }


def _daily(sessions, payments) -> list[dict]:
    """Una fila por día de tutoría: cuántas pasaron a cada estado y cuánto se cobró ese día."""
    tz = timezone.get_current_timezone()
    days: dict[str, dict] = {}

    def row(day):
        return days.setdefault(day.isoformat(), {'date': day.isoformat(), 'total': 0, 'scheduled': 0,
                                                 'completed': 0, 'cancelled': 0, 'collected': 0})

    for r in (sessions.annotate(day=TruncDate('post__starts_at', tzinfo=tz)).values('day')
              .annotate(total=Count('id'), scheduled=Count('id', filter=Q(status=S.SCHEDULED)),
                        completed=Count('id', filter=Q(status=S.COMPLETED)),
                        cancelled=Count('id', filter=Q(status=S.CANCELLED))).order_by('day')):
        target = row(r['day'])
        target.update(total=r['total'], scheduled=r['scheduled'], completed=r['completed'], cancelled=r['cancelled'])
    for r in (payments.filter(status=Payment.Status.APPROVED, refund_status=Payment.Refund.NONE)
              .annotate(day=TruncDate('session__post__starts_at', tzinfo=tz)).values('day')
              .annotate(cents=Sum('amount_in_cents')).order_by('day')):
        if r['day'] is not None:
            row(r['day'])['collected'] = _pesos(r['cents'])
    return [days[k] for k in sorted(days)]


def _subject_rows(sessions) -> list[dict]:
    rows = (sessions.values('post__subject_id', 'post__subject__name', 'post__subject__category__name')
            .annotate(total=Count('id'), completed=Count('id', filter=Q(status=S.COMPLETED)),
                      cancelled=Count('id', filter=Q(status=S.CANCELLED)))
            .order_by('-total', 'post__subject__name'))
    return [{
        'subject_id': str(r['post__subject_id']), 'subject': r['post__subject__name'],
        'category': r['post__subject__category__name'], 'total': r['total'], 'completed': r['completed'],
        'cancelled': r['cancelled'], 'cancellation_rate': round(r['cancelled'] / r['total'], 3),
    } for r in rows]


def _tutor_rows(sessions) -> list[dict]:
    rows = (SessionParticipant.objects.filter(role=SessionParticipant.Role.TUTOR, session__in=sessions)
            .values('account_id', 'account__full_name')
            .annotate(total=Count('session', distinct=True),
                      completed=Count('session', distinct=True, filter=Q(session__status=S.COMPLETED)),
                      cancelled=Count('session', distinct=True, filter=Q(session__status=S.CANCELLED)))
            .order_by('-total', 'account__full_name'))
    return [{
        'tutor_id': str(r['account_id']), 'tutor': r['account__full_name'], 'total': r['total'],
        'completed': r['completed'], 'cancelled': r['cancelled'],
        'cancellation_rate': round(r['cancelled'] / r['total'], 3) if r['total'] else 0.0,
    } for r in rows]


def collect(start: date | None = None, end: date | None = None, include_demo: bool = False,
            subject_id: int | None = None, tutor_id: int | None = None, status: str | None = None) -> dict:
    """Devuelve las métricas del periodo y de los filtros. Sin filtros de materia, tutor o estado, cuenta todo."""
    lifecycle.complete_due_sessions()  # que "realizadas" y "programadas" estén al día
    since, until = _day_bounds(start, end)

    users = Account.objects.filter(is_local_admin=False)
    sessions = TutoringSession.objects.all()
    posts = Post.objects.all()
    if not include_demo:
        users = users.exclude(email__startswith=DEMO_EMAIL_PREFIX)
        sessions = sessions.exclude(participants__account__email__startswith=DEMO_EMAIL_PREFIX)
        posts = posts.exclude(author__email__startswith=DEMO_EMAIL_PREFIX)
    new_users = users
    if since:
        sessions, posts, new_users = (sessions.filter(post__starts_at__gte=since), posts.filter(starts_at__gte=since),
                                      new_users.filter(date_joined__gte=since))
    if until:
        sessions, posts, new_users = (sessions.filter(post__starts_at__lte=until), posts.filter(starts_at__lte=until),
                                      new_users.filter(date_joined__lte=until))

    # Opciones de los filtros: las materias y tutores que aparecen en el periodo, antes de filtrar.
    tutor_ids = SessionParticipant.objects.filter(role=SessionParticipant.Role.TUTOR, session__in=sessions) \
        .values_list('account_id', flat=True)
    options = {
        'subjects': [{'id': str(s.pk), 'name': s.name} for s in
                     Subject.objects.filter(post__sessions__in=sessions).distinct().order_by('name')],
        'tutors': [{'id': str(a.pk), 'name': a.full_name} for a in
                   Account.objects.filter(pk__in=set(tutor_ids)).order_by('full_name')],
        'statuses': [{'id': v, 'name': n} for v, n in S.choices],
    }

    if subject_id:
        sessions = sessions.filter(post__subject_id=subject_id)
        posts = posts.filter(subject_id=subject_id)
    if tutor_id:
        taught = SessionParticipant.objects.filter(account_id=tutor_id, role=SessionParticipant.Role.TUTOR)
        sessions = sessions.filter(id__in=taught.values('session_id'))
        posts = posts.filter(author_id=tutor_id)
    if status:
        sessions = sessions.filter(status=status)

    profiles = TutorProfile.objects.filter(active=True, account__in=users)
    by_subject = _subject_rows(sessions)
    overall = _sessions_by_status(sessions)
    payments = Payment.objects.filter(session_id__in=sessions.values('id'))

    return {
        'period': {'from': start.isoformat() if start else None, 'to': end.isoformat() if end else None},
        'include_demo': include_demo,
        'filters': {'subject_id': subject_id and str(subject_id), 'tutor_id': tutor_id and str(tutor_id),
                    'status': status or None},
        'options': options,
        'users': {
            'total': users.count(),
            'new_in_period': new_users.count() if (since or until) else None,
            'tutors_approved': profiles.filter(approval_status=TutorProfile.Approval.APPROVED).count(),
            'tutors_pending': profiles.filter(approval_status=TutorProfile.Approval.PENDING).count(),
            'tutors_rejected': profiles.filter(approval_status=TutorProfile.Approval.REJECTED).count(),
        },
        'sessions': {**overall, 'by_subject': by_subject, 'by_tutor': _tutor_rows(sessions)[:10]},
        'revenue': _money(payments),
        'daily': _daily(sessions, payments),
        'cancellations': {
            'sessions_cancelled': overall['cancelled'],
            'rate': overall['cancellation_rate'],
            'posts_withdrawn': posts.filter(status=Post.Status.CANCELLED).count(),
            'by_subject': [x for x in by_subject if x['cancelled']][:10],
        },
    }
