from datetime import date

from rest_framework import permissions
from rest_framework.response import Response
from rest_framework.views import APIView

from config.errors import DomainError

from . import services


def _int(value, name: str) -> int | None:
    if value in (None, ''):
        return None
    try:
        return int(value)
    except ValueError:
        raise DomainError('INVALID', f'"{name}" debe ser un número.')


class Recommendations(APIView):
    """GET /ai/recommendations/?subject_id=&date=AAAA-MM-DD&part_of_day=MORNING|AFTERNOON|EVENING&max_price=

    Tutores (y clases abiertas) que encajan con la materia, el horario y el presupuesto, con la razón de cada uno.
    """
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        p = request.query_params
        try:
            day = date.fromisoformat(p['date']) if p.get('date') else None
        except ValueError:
            raise DomainError('INVALID', '"date" debe tener el formato AAAA-MM-DD.')
        return Response(services.recommend(
            request.user, subject_id=_int(p.get('subject_id'), 'subject_id'), day=day,
            part_of_day=p.get('part_of_day') or None, max_price=_int(p.get('max_price'), 'max_price')))


class NaturalSearch(APIView):
    """POST /ai/search/ {query} — "tutor de cálculo mañana en la tarde, máximo 30 mil"."""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        query = request.data.get('query', '')
        return Response(services.search_natural_language(request.user, query if isinstance(query, str) else ''))
