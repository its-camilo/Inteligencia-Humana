"""Promedio real de calificaciones, para anotar en una sola consulta (sin N+1)."""
from django.db.models import Avg, Count, IntegerField, OuterRef, Subquery, Value
from django.db.models.functions import Coalesce

from .models import Review


def rating_annotations() -> dict:
    """Uso: `Account.objects.annotate(**rating_annotations())`. Solo cuentan las reseñas visibles.

    Subconsultas en vez de `Avg`/`Count` con unión: así no se multiplican filas al combinar con
    materias o franjas, ni se descuadra `completed_tutorings`.
    """
    own = Review.objects.filter(tutor=OuterRef('pk'), status=Review.Status.VISIBLE).order_by().values('tutor')
    return {
        'rating_avg': Subquery(own.annotate(v=Avg('rating')).values('v')),
        'rating_count': Coalesce(Subquery(own.annotate(v=Count('pk')).values('v'), output_field=IntegerField()),
                                 Value(0)),
    }


def rating_of(account) -> tuple[float | None, int]:
    """(promedio redondeado a 1 decimal o None, cantidad). Usa la anotación si existe; si no, una consulta."""
    if hasattr(account, 'rating_count'):
        avg, count = getattr(account, 'rating_avg', None), account.rating_count
    else:
        agg = Review.objects.filter(tutor=account, status=Review.Status.VISIBLE).aggregate(a=Avg('rating'), c=Count('pk'))
        avg, count = agg['a'], agg['c']
    return (round(float(avg), 1) if avg is not None and count else None), count or 0
