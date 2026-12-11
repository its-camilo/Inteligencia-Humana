"""Búsqueda y recomendación sobre los datos reales del catálogo (tutores aprobados y ofertas abiertas).

Nada se inventa: todo lo que se devuelve sale de la base de datos. El modelo de IA, si existe, solo
ayuda a entender la frase (ver services.py); el ranking es siempre este, con reglas.
"""
from dataclasses import dataclass, field, replace
from datetime import date, datetime, time, timedelta

from django.db.models import Count, Q
from django.utils import timezone

from accounts.availability import describe, slot_on_day
from accounts.models import Account, TutorProfile
from accounts.serializers import TutorCardSerializer
from catalog.models import Subject
from config.search import match_words
from reviews.stats import rating_annotations
from tutoring.models import Post, completed_as_tutor
from tutoring.serializers import PostViewSerializer

from .parsing import MAX_RANGE_DAYS, PART_OF_DAY_HOURS, Filters

TUTOR_TEXT_FIELDS = ('full_name', 'tutor_profile__bio', 'tutor_profile__subjects__name')
OFFER_TEXT_FIELDS = ('title', 'description', 'subject__name', 'author__full_name')
DEFAULT_LIMIT = 6


@dataclass
class Result:
    tutors: list = field(default_factory=list)
    offers: list = field(default_factory=list)
    relaxed: list = field(default_factory=list)  # filtros que hubo que soltar para encontrar algo


def _window(day: date, part: str | None):
    """Intervalo de ese día (hora local) que cubre la franja pedida, o el día completo."""
    tz = timezone.get_current_timezone()
    if part:
        start_h, end_h = PART_OF_DAY_HOURS[part]
        return datetime.combine(day, time(start_h), tz), datetime.combine(day, time(end_h), tz)
    return datetime.combine(day, time.min, tz), datetime.combine(day + timedelta(days=1), time.min, tz)


def _days(f: Filters):
    if not f.date_from:
        return []
    end = min(f.date_to or f.date_from, f.date_from + timedelta(days=MAX_RANGE_DAYS))
    return [f.date_from + timedelta(days=i) for i in range((end - f.date_from).days + 1)]


def _overlaps_window(starts, ends, f: Filters) -> bool:
    """¿El intervalo [starts, ends) toca la fecha y franja pedidas?"""
    if not f.has_schedule:
        return True
    if f.date_from:
        days = _days(f)
    else:  # solo franja ("en la tarde"): cualquier día que cubra el intervalo
        first, last = timezone.localdate(starts), timezone.localdate(ends)
        days = [first + timedelta(days=i) for i in range(min((last - first).days, MAX_RANGE_DAYS) + 1)]
    for day in days:
        w_start, w_end = _window(day, f.part_of_day)
        if starts < w_end and ends > w_start:
            return True
    return False


def _slot_fits(slot, f: Filters) -> bool:
    """¿La franja semanal se repite en la fecha o parte del día pedidas?

    Sin fecha se mira la semana que viene: cualquier día que la franja cubra cuenta.
    """
    tz = timezone.get_current_timezone()
    days = _days(f) if f.date_from else [timezone.localdate() + timedelta(days=i) for i in range(7)]
    for day in days:
        if not slot_on_day(slot, day):
            continue
        if _overlaps_window(datetime.combine(day, slot.start_time, tz), datetime.combine(day, slot.end_time, tz), f):
            return True
    return False


def _money(value: int) -> str:
    return '$' + f'{value:,}'.replace(',', '.')


def _tutor_queryset(f: Filters):
    qs = (Account.objects.filter(is_active=True, tutor_profile__active=True,
                                 tutor_profile__approval_status=TutorProfile.Approval.APPROVED)
          .select_related('tutor_profile')
          .prefetch_related('tutor_profile__subjects', 'tutor_profile__availability')
          .annotate(completed_tutorings=completed_as_tutor(), **rating_annotations()))
    if f.subject_ids:
        qs = qs.filter(tutor_profile__subjects__id__in=f.subject_ids)
    elif f.text:
        qs = match_words(qs, f.text, *TUTOR_TEXT_FIELDS)
    return qs.distinct()


def _offer_queryset(f: Filters):
    qs = (Post.objects.filter(type=Post.Type.OFFER, status=Post.Status.OPEN, target_tutor__isnull=True,
                              starts_at__gt=timezone.now(), author__is_active=True)
          .exclude(author__tutor_profile__approval_status='REJECTED')  # tutor rechazado: fuera de la cartelera
          .select_related('author__tutor_profile', 'subject__category')
          .annotate(response_count=Count('responses', filter=Q(responses__status__in=['PENDING', 'ACCEPTED', 'REJECTED']),
                                         distinct=True),
                    accepted_count=Count('responses', filter=Q(responses__status='ACCEPTED'), distinct=True)))
    if f.subject_ids:
        qs = qs.filter(subject_id__in=f.subject_ids)
    elif f.text:
        qs = match_words(qs, f.text, *OFFER_TEXT_FIELDS)
    if f.max_price:
        qs = qs.filter(price__lte=f.max_price)
    if f.modality:
        qs = qs.filter(modality=f.modality)
    return qs


def _find_offers(f: Filters, viewer: Account, limit: int) -> list[Post]:
    offers = [p for p in _offer_queryset(f).exclude(author=viewer).order_by('starts_at')[:200]
              if _overlaps_window(p.starts_at, p.ends_at, f)]
    return offers[:limit]


def _score_tutor(tutor: Account, f: Filters, offers_by_author: dict, favorites: set) -> tuple[int, list[str]]:
    """Puntaje y razones en lenguaje cotidiano. Mayor es mejor."""
    profile = tutor.tutor_profile
    score, reasons = 0, []
    taught = {s.id: s.name for s in profile.subjects.all()}
    matched = [taught[i] for i in f.subject_ids if i in taught]
    if matched:
        score += 40
        reasons.append('Enseña ' + ', '.join(matched))
    slots = list(profile.availability.all())
    fitting = [s for s in slots if _slot_fits(s, f)] if f.has_schedule else slots
    if f.has_schedule and fitting:
        score += 25
        reasons.append(f'Tiene horario libre {describe(fitting[0])}')
    elif fitting:
        score += 10
        reasons.append('Tiene horarios disponibles')
    offers = offers_by_author.get(tutor.pk, [])
    if offers:
        cheapest = min(p.price for p in offers)
        score += 15 if (not f.max_price or cheapest <= f.max_price) else 0
        reasons.append(f'Tiene una clase abierta desde {_money(cheapest)}')
    completed = getattr(tutor, 'completed_tutorings', 0) or 0
    if completed:
        score += min(completed, 10) * 2
        reasons.append(f'{completed} tutoría{"s" if completed != 1 else ""} realizada{"s" if completed != 1 else ""}')
    if tutor.pk in favorites:
        score += 5
        reasons.append('Está en tus favoritos')
    return score, reasons


def _run(f: Filters, viewer: Account, limit: int) -> Result:
    result = Result()
    if f.kind != 'tutors':
        result.offers = _find_offers(f, viewer, limit)
    if f.kind != 'offers':
        tutors = list(_tutor_queryset(f).exclude(pk=viewer.pk))
        if f.has_schedule:  # con fecha o franja pedida, solo tutores con un horario que encaje
            tutors = [t for t in tutors if any(_slot_fits(s, f) for s in t.tutor_profile.availability.all())]
        author_ids = [t.pk for t in tutors]
        offers_by_author: dict[int, list] = {}
        for p in _offer_queryset(replace(f, max_price=None)).filter(author_id__in=author_ids):
            offers_by_author.setdefault(p.author_id, []).append(p)
        favorites = set(viewer.favorite_tutors.values_list('tutor_id', flat=True))
        scored = [(_score_tutor(t, f, offers_by_author, favorites), t) for t in tutors]
        scored.sort(key=lambda x: (-x[0][0], x[1].full_name))
        for (score, reasons), tutor in scored[:limit]:
            result.tutors.append({**TutorCardSerializer(tutor).data, 'score': score, 'reasons': reasons})
    return result


def search(f: Filters, viewer: Account, limit: int = DEFAULT_LIMIT) -> Result:
    """Resultados para los filtros. Si no hay nada, suelta primero el horario y luego el precio y lo avisa."""
    result = _run(f, viewer, limit)
    if result.tutors or result.offers:
        return result
    for drop, label in ((('date_from', 'date_to', 'part_of_day'), 'horario'), (('max_price',), 'presupuesto')):
        if not any(getattr(f, name) for name in drop):
            continue
        f = replace(f, **{name: None for name in drop})
        relaxed = _run(f, viewer, limit)
        relaxed.relaxed = result.relaxed + [label]
        result = relaxed
        if result.tutors or result.offers:
            return result
    return result


def offers_view(posts: list[Post]) -> list[dict]:
    return PostViewSerializer(posts, many=True).data


def subject_names(ids) -> list[str]:
    return list(Subject.objects.filter(pk__in=ids).values_list('name', flat=True))
