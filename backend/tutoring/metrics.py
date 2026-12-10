"""Métricas para la administración: usuarios, tutorías por materia y cancelaciones.

Por defecto cuenta solo datos reales: deja fuera las cuentas demo (`demo.*`, ver synthetic.py) y
las tutorías donde participa una, y a los administradores locales. `include_demo=True` las suma.
"""
from datetime import date, datetime, time

from django.db.models import Count, Q
from django.utils import timezone

from accounts.models import Account, TutorProfile

from . import lifecycle
from .models import Post, TutoringSession
from .synthetic import DEMO_EMAIL_PREFIX

S = TutoringSession.Status


def _day_bounds(start: date | None, end: date | None):
    tz = timezone.get_current_timezone()
    return (datetime.combine(start, time.min, tz) if start else None,
            datetime.combine(end, time.max, tz) if end else None)


def _sessions_by_status(qs) -> dict:
    row = qs.aggregate(
        total=Count('id'),
        scheduled=Count('id', filter=Q(status=S.SCHEDULED)),
        completed=Count('id', filter=Q(status=S.COMPLETED)),
        cancelled=Count('id', filter=Q(status=S.CANCELLED)),
    )
    row['cancellation_rate'] = round(row['cancelled'] / row['total'], 3) if row['total'] else 0.0
    return row


def collect(start: date | None = None, end: date | None = None, include_demo: bool = False) -> dict:
    """Devuelve las métricas. `start` y `end` (días, ambos incluidos) acotan por fecha de la tutoría y de alta."""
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

    profiles = TutorProfile.objects.filter(active=True, account__in=users)
    by_subject = (sessions.values('post__subject_id', 'post__subject__name', 'post__subject__category__name')
                  .annotate(total=Count('id'),
                            completed=Count('id', filter=Q(status=S.COMPLETED)),
                            cancelled=Count('id', filter=Q(status=S.CANCELLED)))
                  .order_by('-total', 'post__subject__name'))
    subjects = [{
        'subject_id': str(r['post__subject_id']), 'subject': r['post__subject__name'],
        'category': r['post__subject__category__name'], 'total': r['total'], 'completed': r['completed'],
        'cancelled': r['cancelled'], 'cancellation_rate': round(r['cancelled'] / r['total'], 3),
    } for r in by_subject]
    overall = _sessions_by_status(sessions)

    return {
        'period': {'from': start.isoformat() if start else None, 'to': end.isoformat() if end else None},
        'include_demo': include_demo,
        'users': {
            'total': users.count(),
            'new_in_period': new_users.count() if (since or until) else None,
            'tutors_approved': profiles.filter(approval_status=TutorProfile.Approval.APPROVED).count(),
            'tutors_pending': profiles.filter(approval_status=TutorProfile.Approval.PENDING).count(),
            'tutors_rejected': profiles.filter(approval_status=TutorProfile.Approval.REJECTED).count(),
        },
        'sessions': {**overall, 'by_subject': subjects},
        'cancellations': {
            'sessions_cancelled': overall['cancelled'],
            'rate': overall['cancellation_rate'],
            'posts_withdrawn': posts.filter(status=Post.Status.CANCELLED).count(),
            'by_subject': [x for x in subjects if x['cancelled']][:10],
        },
    }
