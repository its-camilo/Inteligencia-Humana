from datetime import date

from rest_framework import permissions
from rest_framework.response import Response
from rest_framework.views import APIView

from config.errors import DomainError

from .assistant import service as assistant_service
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


class AssistantMessage(APIView):
    """POST /assistant/message/ {text, draft_token?, pick?} — una frase o la elección de una opción.

    Responde con `type`: message, search, clarify (falta un dato), options (elige una opción) o proposal
    (tarjeta para confirmar). Nunca ejecuta una acción que cambie datos.
    """
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        text = request.data.get('text', '')
        draft_token = request.data.get('draft_token') or None
        pick = request.data.get('pick')
        if not isinstance(text, str) or (draft_token is not None and not isinstance(draft_token, str)):
            raise DomainError('INVALID', 'El mensaje no es válido.')
        if pick is not None:
            if not isinstance(pick, str) or len(pick) > 60:
                raise DomainError('INVALID', 'Opción no válida.')
            pick = pick or None
        return Response(assistant_service.handle(request.user, text, draft_token, pick))


class AssistantProposalConfirm(APIView):
    """POST /assistant/proposals/<id>/confirm/ — ejecuta la acción de la tarjeta (una sola vez)."""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk):
        return Response(assistant_service.confirm(request.user, pk))


class AssistantProposalCancel(APIView):
    """POST /assistant/proposals/<id>/cancel/ — descarta la tarjeta sin cambiar nada."""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk):
        return Response(assistant_service.cancel(request.user, pk))


class AssistantHistory(APIView):
    """DELETE /assistant/history/ — borra las propuestas guardadas de la persona."""
    permission_classes = [permissions.IsAuthenticated]

    def delete(self, request):
        assistant_service.clear_history(request.user)
        return Response(status=204)
