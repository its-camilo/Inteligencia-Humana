"""Paginación opcional de listas públicas (cartelera y tutores).

Sin `page` ni `page_size` la respuesta sigue siendo la lista completa de siempre, para que el móvil y el
servidor MCP no cambien. Con cualquiera de los dos parámetros la respuesta es:

    {"count": 137, "page": 2, "page_size": 20, "results": [...]}

la misma forma que usa la bitácora de auditoría (`/api/admin/audit/`). `page` empieza en 1. `page_size`
tiene 20 por defecto y como máximo 50.
"""
from typing import Callable, Mapping, NamedTuple

from .errors import DomainError

DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 50


class PageRequest(NamedTuple):
    page: int
    size: int


def _positive_int(raw: str, name: str) -> int:
    try:
        value = int(raw)
    except (TypeError, ValueError):
        value = 0
    if value < 1:
        raise DomainError('INVALID', f'{name} debe ser un número entero mayor que cero.')
    return value


def page_request(params: Mapping[str, str]) -> PageRequest | None:
    """La página pedida, o None si la petición no pidió paginación."""
    if 'page' not in params and 'page_size' not in params:
        return None
    page = _positive_int(params.get('page') or '1', 'page')
    size = min(_positive_int(params.get('page_size') or str(DEFAULT_PAGE_SIZE), 'page_size'), MAX_PAGE_SIZE)
    return PageRequest(page, size)


def page_payload(queryset, request: PageRequest, to_data: Callable[[list], list]) -> dict:
    """Cuenta todas las filas y serializa solo las de la página pedida."""
    start = (request.page - 1) * request.size
    rows = list(queryset[start:start + request.size])
    return {
        'count': queryset.count(),
        'page': request.page,
        'page_size': request.size,
        'results': to_data(rows),
    }
