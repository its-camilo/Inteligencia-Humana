"""Caché del servidor para lo que no depende de quién pregunta.

Backend: Redis (`REDIS_URL`) en producción; LocMem en desarrollo y CI sin Redis.

- Catálogo (categorías y materias): 1 hora. Se invalida al cambiar modelos o tras `loaddata catalog`.
- Listas públicas (cartelera y tutores): 30 segundos, SOLO para peticiones anónimas sin
  `author_id`. Una respuesta autenticada puede ser personalizada, así que nunca se comparte.

Invalidación: todas las listas públicas llevan una versión. Cada mutación que cambia lo que
se ve en la cartelera o en la búsqueda de tutores cambia esa versión, y las entradas viejas
dejan de encontrarse. Un token nuevo (no un contador) evita que una versión reciclada revele
datos viejos si una entrada expira.

Sin Redis, LocMem vive en cada proceso; con un solo worker de gunicorn la invalidación es exacta.
Con Redis, la caché y el throttling de DRF se comparten entre procesos.
"""
import functools
import hashlib
import json
import uuid
from collections.abc import Callable, Mapping

from django.core.cache import cache
from django.db import transaction

from .search import query_words

CATALOG_TTL = 60 * 60
PUBLIC_LIST_TTL = 30
CATALOG_CATEGORIES_KEY = 'ih:catalog:categories'
CATALOG_SUBJECTS_KEY = 'ih:catalog:subjects'
_VERSION_KEY = 'ih:public:version'


def invalidate_catalog() -> None:
    cache.delete_many([CATALOG_CATEGORIES_KEY, CATALOG_SUBJECTS_KEY])


def public_version() -> str:
    token = cache.get(_VERSION_KEY)
    if token is None:
        token = uuid.uuid4().hex
        cache.add(_VERSION_KEY, token, None)
        token = cache.get(_VERSION_KEY, token)
    return token


def invalidate_public() -> None:
    """Hace obsoletas las listas públicas.

    Se llama al final de cada mutación y otra vez al confirmar la transacción: así una lectura
    concurrente que vio datos viejos antes del commit no puede volver a guardarlos como vigentes.
    """
    _rotate()
    transaction.on_commit(_rotate)


def _rotate() -> None:
    cache.set(_VERSION_KEY, uuid.uuid4().hex, None)


def invalidates_public(fn: Callable) -> Callable:
    """Decorador para funciones de servicio que cambian publicaciones, respuestas o tutores."""
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        result = fn(*args, **kwargs)
        invalidate_public()
        return result
    return wrapper


def _normalized(params: Mapping[str, str]) -> dict[str, str]:
    """Parámetros en forma canónica: sin vacíos y con el texto de búsqueda normalizado."""
    out = {}
    for key in params:
        value = params.get(key, '').strip()
        if key == 'text':
            value = ' '.join(query_words(value))
        if value:
            out[key] = value
    return out


def _key(scope: str, params: Mapping[str, str]) -> str:
    canonical = json.dumps(sorted(_normalized(params).items()), ensure_ascii=False)
    digest = hashlib.sha256(canonical.encode()).hexdigest()
    return f'ih:list:{scope}:{public_version()}:{digest}'


def cached_public_list(scope: str, request, params: Mapping[str, str], build: Callable[[], list],
                       *, cacheable: bool = True) -> list:
    """Devuelve la lista pública desde caché si la petición es anónima; si no, la construye.

    `build` debe devolver listas de dicts simples (no serializers ni ReturnList), porque la
    caché los guarda con pickle.
    """
    if request.user.is_authenticated or not cacheable:
        return build()
    key = _key(scope, params)
    data = cache.get(key)
    if data is None:
        data = build()
        cache.set(key, data, PUBLIC_LIST_TTL)
    return data
